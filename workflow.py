import os
import sys
import time
import subprocess
import shutil
from datetime import datetime

# ==============================================================================
# 1. 全局配置 (Global Configuration)
# ==============================================================================

# --- 基准目录 ---
BASE_DIR = "/Users/huangkai/Documents/Share/opm-data"

# --- 脚本路径 (全部在基准目录下) ---
SCRIPT_EXTRACT = os.path.join(BASE_DIR, "extract.py")
SCRIPT_SULFUR = os.path.join(BASE_DIR, "sulfur.py")
SCRIPT_DATAMOD = os.path.join(BASE_DIR, "data_mod.py")

# --- 案例路径配置 ---
# 输入目录 (存放 .DATA 文件)
CASE_INPUT_DIR = os.path.join(BASE_DIR, "spe1/case1Input")
# 输出目录 (存放 .UNRST, .PRT, CSV 等)
CASE_OUTPUT_DIR = os.path.join(BASE_DIR, "spe1/case1outputs")  # 保持您的拼写 

# --- 关键文件名 ---
# 目标输入文件 (会被反复覆写)
TARGET_DATA_FILE = os.path.join(CASE_INPUT_DIR, "SPE1CASE1.DATA")

# OPM 输出的动态结果文件 (每次运行 flow 都会覆盖这个文件)
RESULT_UNRST_FILE = os.path.join(CASE_OUTPUT_DIR, "SPE1CASE1.UNRST")

# 中间交换文件
CSV_ALL_PARAMS = os.path.join(CASE_OUTPUT_DIR, "SPE1_All_Params.csv")
CSV_UPDATED_STATIC = os.path.join(CASE_OUTPUT_DIR, "SPE1_Updated_Static.csv")

# 结果归档目录与命名前缀（用于 ResInsight 时间序列浏览）
ARCHIVE_DIR = os.path.join(CASE_OUTPUT_DIR, "Archive_10Years")
ARCHIVE_PREFIX = "SPE1"

# --- 迭代设置 ---
TOTAL_STEPS = 120    # 总循环次数
OPM_CMD = "flow"     # OPM 求解器命令

# ==============================================================================
# 2. 辅助函数
# ==============================================================================

def log(step, message, level="INFO"):
    timestamp = datetime.now().strftime("%H:%M:%S")
    color = "\033[92m" if level == "INFO" else "\033[91m"
    reset = "\033[0m"
    print(f"[{timestamp}] [LOOP {step:03d}] {color}[{level}]{reset} {message}")

def check_file(filepath, desc):
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"找不到{desc}: {filepath}")

# ==============================================================================
# 3. 主工作流
# ==============================================================================

def main():
    print("="*60)
    print("OPM 硫沉积松耦合迭代工作流 (Overwrite Mode)")
    print(f"脚本目录: {BASE_DIR}")
    print(f"目标文件: {TARGET_DATA_FILE}")
    print("="*60)

    # 0. 预检
    if not os.path.exists(TARGET_DATA_FILE):
        print(f"❌ 错误: 输入目录下找不到 {os.path.basename(TARGET_DATA_FILE)}")
        print("请确保您已手动将初始 DATA 文件放入 case1Input 目录，并将 TSTEP 设为 1 步。")
        sys.exit(1)

    # --- 设置环境变量 (供子脚本使用) ---
    env = os.environ.copy()
    
    # Extract 模块配置
    env["OPM_EXTRACT_INPUT"] = RESULT_UNRST_FILE
    env["OPM_EXTRACT_OUTPUT"] = CSV_ALL_PARAMS
    
    # Sulfur 模块配置
    env["OPM_SULFUR_INPUT"] = CSV_ALL_PARAMS
    env["OPM_SULFUR_OUTPUT"] = CSV_UPDATED_STATIC
    
    # DataMod 模块配置
    # 注意: TEMPLATE 和 OUTPUT 都指向同一个文件，实现"覆写"
    env["OPM_TEMPLATE_DATA"] = TARGET_DATA_FILE 
    env["OPM_STATIC_CSV"] = CSV_UPDATED_STATIC
    env["OPM_OUTPUT_DATA_DIR"] = CASE_INPUT_DIR # DataMod 会生成到这里

    # 确保归档目录可用
    try:
        os.makedirs(ARCHIVE_DIR, exist_ok=True)
    except Exception as e:
        print(f"❌ 错误: 无法创建归档目录 {ARCHIVE_DIR}: {e}")
        sys.exit(1)

    # ================= 循环开始 =================
    for current_loop in range(1, TOTAL_STEPS + 1):
        print(f"\n>>> 第 {current_loop} / {TOTAL_STEPS} 次循环 <<<")
        loop_start = time.time()

        try:
            # ------------------------------------------------------
            # Step 1: 调用 OPM 求解器
            # ------------------------------------------------------
            log(current_loop, f"运行 OPM 求解器...")
            cmd_flow = [OPM_CMD, TARGET_DATA_FILE, f"--output-dir={CASE_OUTPUT_DIR}"]
            
            # 运行 flow (隐藏标准输出，只显示错误)
            subprocess.run(cmd_flow, check=True, stdout=subprocess.DEVNULL)
            
            # 确保结果文件生成了
            check_file(RESULT_UNRST_FILE, "OPM 结果文件 (.UNRST)")

            # ------------------------------------------------------
            # Step 2: 提取动态参数 (Extract)
            # ------------------------------------------------------
            log(current_loop, "提取动态参数 (extract.py)...")
            subprocess.run(["python3", SCRIPT_EXTRACT], check=True, env=env)
            
            check_file(CSV_ALL_PARAMS, "提取出的参数 CSV")

            # ------------------------------------------------------
            # Step 3: 计算硫沉积 (Sulfur)
            # ------------------------------------------------------
            log(current_loop, "计算新静态参数 (sulfur.py)...")
            subprocess.run(["python3", SCRIPT_SULFUR], check=True, env=env)
            
            check_file(CSV_UPDATED_STATIC, "更新后的静态参数 CSV")

            # ------------------------------------------------------
            # Step 4: 覆写输入文件 (Data Mod)
            # ------------------------------------------------------
            log(current_loop, "覆写输入文件 (data_mod.py)...")
            
            # 调用 data_mod。注意：我们需要传递 step_idx 让它知道是第几步
            # 这里使用 python -c 方式调用其中的函数，传入当前循环次数
            # 注意：data_mod 如果是 overwrite 模式，它输出的文件名需要控制
            # 我们假设 data_mod.create_iter_data_file 会生成 ITER_X.DATA
            # 但您的要求是"覆盖原有的 .DATA"。
            
            # 为了满足您的"覆盖"要求，我们需要对 data_mod.py 的调用稍作调整：
            # 让 data_mod 生成一个临时文件，然后我们把它重命名为 SPE1CASE1.DATA
            
            cmd_mod = [
                "python3", "-c", 
                f"import sys; sys.path.append('{BASE_DIR}'); import data_mod; data_mod.create_iter_data_file({current_loop}, None)"
            ]
            subprocess.run(cmd_mod, check=True, env=env)
            
            # DataMod 默认生成 ITER_{loop}.DATA。我们需要把它“变成了” SPE1CASE1.DATA
            # 这样下一次循环 OPM 读的又是 SPE1CASE1.DATA，但内容已经是新的了
            generated_file = os.path.join(CASE_INPUT_DIR, f"ITER_{current_loop}.DATA")
            if os.path.exists(generated_file):
                log(current_loop, f"将 {os.path.basename(generated_file)} 覆写为 SPE1CASE1.DATA")
                # 移动并覆盖
                os.rename(generated_file, TARGET_DATA_FILE)
            else:
                raise FileNotFoundError(f"data_mod 未生成预期的文件: {generated_file}")

            # ------------------------------------------------------
            # Step 4.5: 结果快照存档 (EGRID/UNRST/INIT/DATA)
            # ------------------------------------------------------
            log(current_loop, "归档当前步结果快照到 Archive_10Years ...")

            def _archive_one(src_path, suffix):
                if not os.path.exists(src_path):
                    log(current_loop, f"归档跳过（文件不存在）: {src_path}", "INFO")
                    return
                dst_name = f\"{ARCHIVE_PREFIX}_STEP_{current_loop:03d}.{suffix}\"
                dst_path = os.path.join(ARCHIVE_DIR, dst_name)
                try:
                    shutil.copy2(src_path, dst_path)
                    log(current_loop, f\"已归档 {os.path.basename(src_path)} -> {dst_name}\")
                except Exception as _e:
                    log(
                        current_loop,
                        f\"归档文件失败: {src_path} -> {dst_path}, 原因: {_e}\",
                        "ERROR",
                    )

            # EGRID / UNRST / INIT 在输出目录，DATA 在输入目录
            _archive_one(os.path.join(CASE_OUTPUT_DIR, "SPE1CASE1.EGRID"), "EGRID")
            _archive_one(os.path.join(CASE_OUTPUT_DIR, "SPE1CASE1.UNRST"), "UNRST")
            _archive_one(os.path.join(CASE_OUTPUT_DIR, "SPE1CASE1.INIT"), "INIT")
            _archive_one(TARGET_DATA_FILE, "DATA")

            # ------------------------------------------------------
            # Step 5: 循环结束，准备下一次
            # ------------------------------------------------------
            # 下一次循环开始时，将再次执行 Step 1，读取刚才覆写过的 TARGET_DATA_FILE

        except subprocess.CalledProcessError as e:
            log(current_loop, f"子模块执行失败 (Exit Code: {e.returncode})", "ERROR")
            sys.exit(1)
        except Exception as e:
            log(current_loop, f"工作流异常: {e}", "ERROR")
            sys.exit(1)

        duration = time.time() - loop_start
        log(current_loop, f"循环完成。耗时: {duration:.2f}秒")

    print("\n" + "="*60)
    print("迭代完成！")
    print(f"最终状态文件保留在: {TARGET_DATA_FILE}")
    print("="*60)

if __name__ == "__main__":
    main()