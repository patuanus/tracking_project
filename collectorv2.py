import os
import re
import json
import csv
import argparse
from datetime import datetime

class DataCollector:
    def __init__(self, run_dir):
        self.run_dir = os.path.abspath(run_dir)
        self.collected_data = {}

    def parse_timing_report(self, report_path):
        """Bóc tách WNS, TNS và Critical Path từ setup_timing.rpt"""
        data = {"wns": "N/A", "tns": "N/A", "status": "MISSING_TIMING", 
                "cp": {"start": "N/A", "end": "N/A", "cells": []}}
        
        if not os.path.exists(report_path): return data

        with open(report_path, 'r') as f:
            lines = f.readlines()
            content = "".join(lines)

        m = re.search(r'slack\s+\((?P<st>\w+)\)\s+(?P<val>[-+]?\d*\.\d+|\d+)', content)
        if m:
            val = float(m.group('val'))
            data.update({"wns": val, "status": "PASS" if val >= 0 else "FAIL"})
        
        tns_m = re.search(r'Total Negative Slack\s*:\s*(?P<tns>[-+]?\d*\.\d+|\d+)', content)
        if tns_m: data["tns"] = float(tns_m.group('tns'))

        sp = re.search(r'Startpoint:\s+([^\s]+)', content)
        ep = re.search(r'Endpoint:\s+([^\s]+)', content)
        if sp: data["cp"]["start"] = sp.group(1)
        if ep: data["cp"]["end"] = ep.group(1)

        in_path = False
        for line in lines:
            if "Startpoint:" in line: in_path = True
            if in_path and "data arrival time" in line: break
            if in_path:
                cell_m = re.search(r'^\s*([a-zA-Z0-9_/-]+)/([a-zA-Z0-9_]+)\s+\(([a-zA-Z0-9_]+)\)', line)
                if cell_m:
                    inst, ref = cell_m.group(1), cell_m.group(3)
                    if not data["cp"]["cells"] or data["cp"]["cells"][-1]["inst"] != inst:
                        data["cp"]["cells"].append({"inst": inst, "ref": ref})
        return data

    def parse_qor_report(self, qor_path):
        """Bóc tách Max Cap, Max Tran từ qor.rpt"""
        data = {"max_cap": 0, "max_tran": 0}
        if not os.path.exists(qor_path): return data

        with open(qor_path, 'r') as f:
            content = f.read()
            cap = re.search(r'Max Capacitance Violations\s*:\s*(\d+)', content)
            tran = re.search(r'Max Transition Violations\s*:\s*(\d+)', content)
            if cap: data["max_cap"] = int(cap.group(1))
            if tran: data["max_tran"] = int(tran.group(1))
        return data

    def run_collection(self):
        print(f"\n🔍 Harvesting data from: {self.run_dir}")
        # Chỉ quét thư mục bắt đầu bằng số (01_, 02_...)
        stages = [d for d in os.listdir(self.run_dir) 
                  if os.path.isdir(os.path.join(self.run_dir, d)) and re.match(r'^\d+_', d)]
        stages.sort()

        if not stages:
            print("⚠️ Cảnh báo: Không tìm thấy thư mục stage nào (VD: 01_floorplan).")
            return

        for stage in stages:
            s_path = os.path.join(self.run_dir, stage, "reports")
            t_data = self.parse_timing_report(os.path.join(s_path, "setup_timing.rpt"))
            q_data = self.parse_qor_report(os.path.join(s_path, "qor.rpt"))
            
            # THÊM DÒNG NÀY:
            g_data = self.parse_global_timing_report(os.path.join(s_path, "global_timing.rpt"))
            
            ts = "N/A"
            if os.path.exists(s_path):
                ts = datetime.fromtimestamp(os.path.getmtime(s_path)).strftime('%Y-%m-%d %H:%M:%S')

            self.collected_data[stage] = {
                "timestamp": ts,
                "timing": t_data, 
                "qor": q_data,
                "global": g_data   # Gói thêm data global này vào chung
            }

    def export_csv(self):
        """Cập nhật luôn CSV để ném sang Excel không bị thiếu cột"""
        if not self.collected_data: return
        csv_file = os.path.join(self.run_dir, "qor_final_report.csv")
        header = ["Stage", "Report_Time", "Setup_WNS", "Setup_TNS", "Setup_Vios", "Hold_WNS", "Hold_TNS", "Hold_Vios", "Max_Cap", "Status", "Startpoint", "Endpoint"]
        
        with open(csv_file, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(header)
            for s, d in sorted(self.collected_data.items()):
                t, q = d.get("timing", {}), d.get("qor", {})
                g = d.get("global", {"setup": {"wns": "", "tns": "", "num": ""}, "hold": {"wns": "", "tns": "", "num": ""}})
                su, ho = g["setup"], g["hold"]
                writer.writerow([
                    s, d.get("timestamp", ""), su["wns"], su["tns"], su["num"],
                    ho["wns"], ho["tns"], ho["num"], q.get("max_cap", ""),
                    t.get("status", ""), t.get("cp", {}).get("start", ""), t.get("cp", {}).get("end", "")
                ])

    def export_json(self):
        """Xuất file JSON để Dashboard hoặc Tool khác đọc"""
        if not self.collected_data: return
        json_file = os.path.join(self.run_dir, "qor_summary.json")
        with open(json_file, 'w') as f:
            json.dump(self.collected_data, f, indent=4)
        print(f"✅ Đã xuất file JSON: {json_file}")

    def export_html(self):
        """Tạo Dashboard HTML tĩnh cực kỳ rực rỡ với Setup & Hold"""
        if not self.collected_data: return
        html_file = os.path.join(self.run_dir, "qor_dashboard.html")
        html = """<html><head><meta charset='UTF-8'><style>
            body { font-family: 'Segoe UI', sans-serif; margin: 30px; background: #eceff1; }
            h2 { color: #263238; text-align: center; }
            table { width: 100%; border-collapse: collapse; background: white; box-shadow: 0 4px 10px rgba(0,0,0,0.1); border-radius: 8px; overflow: hidden; }
            th, td { padding: 10px; border: 1px solid #cfd8dc; text-align: center; font-size: 14px; }
            th { background: #263238; color: white; }
            .sub-th { background: #455a64; font-size: 12px; }
            .PASS { color: #2e7d32; font-weight: bold; background: #e8f5e9; }
            .FAIL { color: #c62828; font-weight: bold; background: #fbe9e7; }
            .negative { color: #c62828; font-weight: bold; }
            .cp-box { text-align: left; font-size: 12px; font-family: monospace; color: #546e7a; background: #f8f9fa;}
        </style></head><body><h2>🚀 Physical Design QoR Dashboard (Global Timing)</h2><table>
        <tr>
            <th rowspan="2">Stage</th>
            <th colspan="3">Setup (Max)</th>
            <th colspan="3">Hold (Min)</th>
            <th rowspan="2">Max Cap</th>
            <th rowspan="2">Status</th>
            <th rowspan="2">Critical Path (Setup)</th>
        </tr>
        <tr>
            <th class="sub-th">WNS</th><th class="sub-th">TNS</th><th class="sub-th">Vios</th>
            <th class="sub-th">WNS</th><th class="sub-th">TNS</th><th class="sub-th">Vios</th>
        </tr>"""
        
        for s, d in sorted(self.collected_data.items()):
            t, q = d.get("timing", {}), d.get("qor", {})
            g = d.get("global", {
                "setup": {"wns": "N/A", "tns": "N/A", "num": "N/A"},
                "hold":  {"wns": "N/A", "tns": "N/A", "num": "N/A"}
            })
            
            su, ho = g["setup"], g["hold"]
            st = t.get('status', 'UNKNOWN')
            
            # Hàm nhỏ để tô đỏ WNS/TNS nếu bị âm trên HTML
            def fmt(val): return f"<span class='negative'>{val}</span>" if isinstance(val, (int, float)) and val < 0 else val
            
            cp_info = f"<b>{t['cp']['start']}</b> &rarr; <b>{t['cp']['end']}</b>" if st == "FAIL" and t['cp']['start'] != "N/A" else "-"
            
            html += f"<tr><td><b>{s}</b></td>"
            html += f"<td>{fmt(su['wns'])}</td><td>{fmt(su['tns'])}</td><td>{su['num']}</td>"
            html += f"<td>{fmt(ho['wns'])}</td><td>{fmt(ho['tns'])}</td><td>{ho['num']}</td>"
            html += f"<td>{q.get('max_cap', 'N/A')}</td><td class='{st}'>{st}</td><td class='cp-box'>{cp_info}</td></tr>"
            
        with open(html_file, 'w', encoding='utf-8') as f: f.write(html + "</table></body></html>")
        print(f"✅ Đã xuất file HTML Dashboard rực rỡ tại: {html_file}")

    def print_cli(self):
        """In bảng tóm tắt ra Terminal với đầy đủ Setup/Hold"""
        if not self.collected_data: return
        GREEN, RED, YELLOW, RESET, BOLD = '\033[92m', '\033[91m', '\033[93m', '\033[0m', '\033[1m'
        
        print(f"\n{BOLD}{'='*105}{RESET}")
        print(f"{BOLD}📊 GLOBAL TIMING QoR DASHBOARD{RESET}")
        print(f"{BOLD}{'='*105}{RESET}")
        
        header = f"{'STAGE':<14} | {'S-WNS':<7} | {'S-TNS':<8} | {'S-Vio':<5} | {'H-WNS':<7} | {'H-TNS':<8} | {'H-Vio':<5} | {'CAP':<4} | {'STATUS'}"
        print(header)
        print("-" * 105)
        
        for s, d in sorted(self.collected_data.items()):
            t, q = d.get("timing", {}), d.get("qor", {})
            g = d.get("global", {
                "setup": {"wns": "N/A", "tns": "N/A", "num": "N/A"},
                "hold":  {"wns": "N/A", "tns": "N/A", "num": "N/A"}
            })
            su, ho = g["setup"], g["hold"]
            
            st = f"{GREEN}PASS{RESET}" if t.get('status') == "PASS" else f"{RED}FAIL{RESET}"
            if t.get('status') == "MISSING_TIMING": st = f"{YELLOW}MISSING{RESET}"
            
            print(f"{s:<14} | {str(su['wns']):<7} | {str(su['tns']):<8} | {str(su['num']):<5} | {str(ho['wns']):<7} | {str(ho['tns']):<8} | {str(ho['num']):<5} | {str(q.get('max_cap', 0)):<4} | {st}")
        
        print(f"{BOLD}{'='*105}{RESET}\n")
    
    def parse_global_timing_report(self, report_path):
        """Bóc tách Setup/Hold WNS, TNS và NUM (tổng số lỗi) từ bảng global_timing"""
        data = {
            "setup": {"wns": "N/A", "tns": "N/A", "num": 0},
            "hold":  {"wns": "N/A", "tns": "N/A", "num": 0}
        }
        
        if not os.path.exists(report_path): 
            return data

        with open(report_path, 'r') as f:
            lines = f.readlines()

        current_mode = None  # Biến cờ để biết đang đọc Setup hay Hold

        for line in lines:
            # 1. Bật cờ khi gặp tiêu đề
            if "Setup violations" in line:
                current_mode = "setup"
            elif "Hold violations" in line:
                current_mode = "hold"
            
            # 2. Bắt đầu lấy số liệu (Cột số [1] chính là cột 'Total')
            if current_mode:
                if line.startswith("WNS"):
                    data[current_mode]["wns"] = float(line.split()[1])
                elif line.startswith("TNS"):
                    data[current_mode]["tns"] = float(line.split()[1])
                elif line.startswith("NUM"):
                    data[current_mode]["num"] = int(line.split()[1])
                    
        return data
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-dir", "--directory", type=str, default=".", help="Đường dẫn thư mục run")
    args = parser.parse_args()
    
    if not os.path.exists(args.directory):
        print(f"❌ Lỗi: Thư mục {args.directory} không tồn tại.")
    else:
        c = DataCollector(args.directory)
        c.run_collection()
        c.print_cli()
        c.export_csv()
        c.export_json()
        c.export_html()
