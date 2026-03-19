import pandas as pd
import numpy as np
import re
import os
import sys
from datetime import datetime, timedelta

# ================= 配置区域 =================
# 环境变量读取
TEMPLATE_DATA_FILE = os.getenv(
    "OPM_TEMPLATE_DATA",
    "/Users/huangkai/Documents/Share/opm-data/spe1/case1Input/SPE1CASE1.DATA",
)
INPUT_CSV_FILE = os.getenv(
    "OPM_STATIC_CSV",
    "/Users/huangkai/Documents/Share/opm-data/spe1/case1outputs/SPE1_Updated_Static.csv",
)
OUTPUT_DIR = os.getenv(
    "OPM_OUTPUT_DATA_DIR",
    "/Users/huangkai/Documents/Share/opm-data/spe1/case1Input",
)
STEP_DAYS = 30 
# ============================================


def _parse_start_date(content: str):
    """
    从 DATA 文件内容中解析 START 日期，返回 datetime 对象和原始匹配字符串。
    兼容如下形式（同一行或下一行）:
        START  1 'JAN' 2015 /
    或
        START
          1 'JAN' 2015 /
    """
    # 先找包含日期的整段
    pattern = r"START[\s\r\n]+(\d+)\s*'([A-Za-z]{3})'\s+(\d{4})"
    m = re.search(pattern, content, flags=re.IGNORECASE)
    if not m:
        return None, None

    day_str, mon_str, year_str = m.group(1), m.group(2), m.group(3)
    try:
        dt = datetime.strptime(f"{day_str} {mon_str} {year_str}", "%d %b %Y")
    except ValueError:
        return None, None

    return dt, m.group(0)


def _update_start_block(content: str, step_idx: int) -> str:
    """
    根据 step_idx 和 STEP_DAYS 更新 START 历法日期。
    若解析失败或未找到 START，则给出警告并返回原内容。
    """
    base_dt, matched = _parse_start_date(content)
    if base_dt is None or matched is None:
        print("⚠️ [Sched] 未能解析 START 日期，START 将保持不变。请检查模板 DATA 中的 START 格式。")
        return content

    # 计算新的日期：初始 + (step_idx - 1) * STEP_DAYS
    delta_days = (step_idx - 1) * STEP_DAYS
    new_dt = base_dt + timedelta(days=delta_days)
    mon_abbr = new_dt.strftime("%b").upper()
    new_date_str = f"{new_dt.day} '{mon_abbr}' {new_dt.year}"

    print(
        f"   [Sched] START 从 {matched!r} 更新为 "
        f"START {new_date_str} / (step={step_idx}, Δt={delta_days} 天)"
    )

    # 用一个更窄的模式只替换日期行，保留 START 关键字
    date_pattern = r"(START[\s\r\n]+)\d+\s*'[A-Za-z]{3}'\s+\d{4}"

    def repl(match):
        prefix = match.group(1)
        return f"{prefix}{new_date_str}"

    new_content, n_sub = re.subn(date_pattern, repl, content, count=1, flags=re.IGNORECASE)
    if n_sub == 0:
        print("⚠️ [Sched] START 日期替换未生效，原内容将被保留。")
        return content

    # 确保末尾有斜杠（如果原始匹配包括 '/'，文件中一般也会保留）
    # 这里不强行添加 '/'，只负责更新日期本身。
    return new_content

def make_eclipse_block(keyword, values):
    """ 将 Numpy 数组格式化为 Eclipse 关键字块 """
    lines = [f"{keyword}"]
    vals = np.array(values).flatten()
    chunk_size = 10
    
    data_lines = []
    for i in range(0, len(vals), chunk_size):
        chunk = vals[i:i+chunk_size]
        if "PORO" in keyword:
            line_str = " ".join([f"{v:.6f}" for v in chunk])
        else:
            line_str = " ".join([f"{v:.4f}" for v in chunk])
        data_lines.append("   " + line_str)
    
    return "\n".join(lines + data_lines + ["/"])

def remove_keyword_block(content, keyword):
    
    print(f"   [Clean] 正在清除旧的 {keyword} ...")
    
    # 正则表达式详解：
    # (?m)       : 开启多行模式，使 ^ 能够匹配每一行的开头
    # ^          : 匹配行首
    # \s* : 允许关键字前有缩进（空格/Tab）
    # \b{kw}\b   : 全字匹配关键字（防止如 PORO 匹配到 POROSITY）
    # [\s\S]*?   : 非贪婪匹配任意字符（包括换行符），直到遇到下一个斜杠
    # /          : 匹配结束符斜杠
    pattern = rf"(?m)^\s*\b{keyword}\b[\s\S]*?/"
    
    new_content, count = re.subn(pattern, "", content)
    
    if count > 0:
        print(f"       已删除 {count} 处旧定义.")
    else:
        print(f"       未找到旧定义 (可能是干净的模板).")
        
    return new_content

def create_iter_data_file(step_idx, prev_case_name=None):
    print(f"🔄 [Data Mod] 正在生成第 {step_idx} 步的输入文件...")

    # --- 1. 数据准备 ---
    new_poro, new_perm_x, new_perm_y, new_perm_z = None, None, None, None
    has_new_data = False

    if step_idx == 1:
        print(f"   [Init] 第 1 步：仅修改 TSTEP，保留原始静态参数")
    else:
        if not os.path.exists(INPUT_CSV_FILE):
            print(f"❌ [Error] 找不到静态参数文件: {INPUT_CSV_FILE}")
            sys.exit(1)
        try:
            df = pd.read_csv(INPUT_CSV_FILE)
            # 严格按照网格索引排序
            df = df.sort_values(by=['K', 'J', 'I'])
            new_poro = df['PORO'].values
            new_perm_x = df['PERMX'].values
            new_perm_y = df['PERMY'].values
            new_perm_z = df['PERMZ'].values
            has_new_data = True
            print(f"   [Load] 成功加载 CSV 数据。")
        except Exception as e:
            print(f"❌ CSV 读取失败: {e}")
            sys.exit(1)

    # --- 2. 读取模板 ---
    if not os.path.exists(TEMPLATE_DATA_FILE):
        print(f"❌ 找不到模板文件: {TEMPLATE_DATA_FILE}")
        sys.exit(1)

    with open(TEMPLATE_DATA_FILE, 'r') as f:
        content = f.read()

    # --- 3. 净替换 (Clean & Replace) ---
    if has_new_data:
        # A. 清洗旧数据 (现在非常安全，只会删掉真正的定义块)
        keywords_to_remove = ["PORO", "PERMX", "PERMY", "PERMZ"]
        for kw in keywords_to_remove:
            content = remove_keyword_block(content, kw)
        
        # B. 构造新数据块
        block_poro = make_eclipse_block("PORO", new_poro)
        block_permx = make_eclipse_block("PERMX", new_perm_x)
        block_permy = make_eclipse_block("PERMY", new_perm_y)
        block_permz = make_eclipse_block("PERMZ", new_perm_z)
        
        new_props_block = (
            f"\n\n-- [ITERATION {step_idx} UPDATED PROPERTIES]\n"
            f"{block_poro}\n"
            f"{block_permx}\n"
            f"{block_permy}\n"
            f"{block_permz}\n"
            f"-- [END UPDATED PROPERTIES]\n\n"
        )

        # C. 插入新数据
        # 最佳插入位置：PROPS 关键字之前 (即 GRID 部分的末尾)
        if "PROPS" in content:
            content = content.replace("PROPS", new_props_block + "PROPS", 1)
        elif "SOLUTION" in content:
            content = content.replace("SOLUTION", new_props_block + "SOLUTION", 1)
        else:
            # 最后的手段：追加在文件末尾
            content += new_props_block

    # --- 4. 动态更新 START 日期 + 强制覆盖步长 TSTEP ---
    # 4.1 更新 START 历法时间
    content = _update_start_block(content, step_idx)

    # 4.2 使用正则替换掉原有的 TSTEP 块
    new_schedule = f"\nTSTEP\n 1*{STEP_DAYS} /\n"
    pattern_tstep = r"(?m)^\s*TSTEP[\s\S]*?/"
    
    if re.search(pattern_tstep, content):
        content = re.sub(pattern_tstep, new_schedule, content)
        print("   [Sched] 已更新 TSTEP 为单步模式。")
    else:
        # 如果找不到 TSTEP (比如在 INCLUDE 里)，尝试插在 SCHEDULE 后面
        if "SCHEDULE" in content:
             content = content.replace("SCHEDULE", "SCHEDULE\n" + new_schedule, 1)
        else:
             print("⚠️ 警告: 未找到 TSTEP 或 SCHEDULE 关键字，时间步可能未更新！")

    # --- 5. 保存 ---
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    case_name = f"ITER_{step_idx}"
    output_path = os.path.join(OUTPUT_DIR, f"{case_name}.DATA")
    
    with open(output_path, 'w') as f:
        f.write(content)
        
    print(f"✅ [Success] 生成文件: {output_path}")
    return output_path, case_name

if __name__ == "__main__":
    create_iter_data_file(1, None)