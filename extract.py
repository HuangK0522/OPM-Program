import os
import sys
import csv
import numpy as np

# 尝试导入 OPM 库
try:
    from opm.io.ecl import EclFile
except ImportError:
    print("错误: 未找到 'opm' 模块。")
    sys.exit(1)

# ================= 配置区域 =================
# 优先从环境变量读取，如果没有则使用硬编码的默认值
INPUT_FILE_PATH = os.getenv(
    "OPM_EXTRACT_INPUT",
    "/Users/huangkai/Documents/Share/opm-data/spe1/case1outputs/SPE1CASE1.UNRST",
)
OUTPUT_FILE_PATH = os.getenv(
    "OPM_EXTRACT_OUTPUT",
    "/Users/huangkai/Documents/Share/opm-data/spe1/case1outputs/SPE1_All_Params.csv",
)
# ============================================

def get_grid_dimensions(ecl_obj):
    if "INTEHEAD" not in ecl_obj:
        return None, None, None

    try:
        raw = ecl_obj["INTEHEAD"]
        # 兼容处理：有些版本返回列表，有些返回单一对象
        head = raw if isinstance(raw[0], (int, np.integer)) else raw[0]
        
        nx, ny, nz = int(head[8]), int(head[9]), int(head[10])
        print(f"网格尺寸: NX={nx}, NY={ny}, NZ={nz} (Total={nx*ny*nz})")
        return nx, ny, nz
    except Exception as e:
        print(f"读取尺寸失败: {e}")
        return None, None, None

def get_init_file_path(unrst_path):
    """【新增】根据 UNRST 路径推导 INIT 文件路径"""
    base, _ = os.path.splitext(unrst_path)
    # 尝试常见的扩展名变体
    candidates = [base + ".INIT", base + ".init"]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None

def smart_extract(ecl_objs, keyword):
    """
    【修改】在传入的文件对象列表(ecl_objs)中查找关键字。
    优先查列表中的第一个文件(通常是UNRST)，查不到查第二个(INIT)。
    """
    for obj in ecl_objs:
        if keyword in obj:
            try:
                raw = obj[keyword]
                # 判断是否为静态数据（直接是数值）还是动态数据（包含时间步）
                if isinstance(raw[0], (float, int, np.number)):
                    return np.array(list(raw))
                else:
                    # 取最后一个时间步
                    return np.array(list(raw[-1]))
            except:
                continue # 尝试下一个文件
    return None

def main():
    print(f"开始全参数提取...")
    print(f"输入(Dynamic): {INPUT_FILE_PATH}")
    
    if not os.path.exists(INPUT_FILE_PATH):
        print("输入文件不存在。")
        sys.exit(1)
        
    # 1. 加载文件列表 (同时加载 UNRST 和 INIT)
    ecl_files = []
    
    # 加载 UNRST
    try:
        rst = EclFile(INPUT_FILE_PATH)
        ecl_files.append(rst)
    except Exception as e:
        print(f"读取 UNRST 文件失败: {e}")
        sys.exit(1)

    # 【新增】加载 INIT (用于获取 PORO, PERM 等静态参数)
    init_path = get_init_file_path(INPUT_FILE_PATH)
    if init_path:
        print(f"输入(Static) : {init_path}")
        try:
            init = EclFile(init_path)
            ecl_files.append(init) 
        except:
            print(f"[警告] 读取 INIT 文件失败，静态参数可能丢失。")
    else:
        print(f"[警告] 未找到对应的 .INIT 文件，静态参数可能缺失。")

    # 2. 获取几何尺寸
    # 在所有文件中尝试寻找 INTEHEAD
    nx, ny, nz = None, None, None
    for f in ecl_files:
        nx, ny, nz = get_grid_dimensions(f)
        if nx: break
    
    if nx is None:
        print("无法识别网格尺寸，程序终止。")
        sys.exit(1)
    
    total_cells = nx * ny * nz

    # 3. 扫描常用关键字
    candidate_keywords = [
        # --- 核心动态参数 (来自 UNRST) ---
        "PRESSURE", "SWAT", "SGAS", "SOIL", 
        "RS", "RV", "PBUB", "PDEW",
        
        # --- 静态/岩石参数 (来自 INIT) ---
        "PORO", "PERMX", "PERMY", "PERMZ", 
        "TRANX", "TRANY", "TRANZ", "DZNET",
        
        # --- 其他 ---
        "FIPNUM", "SATNUM", "PVTNUM"
    ]

    print(f"正在扫描 {len(candidate_keywords)} 个标准参数...")
    
    extracted_data = {}

    for keyword in candidate_keywords:
        # 传入文件列表进行查找
        data_arr = smart_extract(ecl_files, keyword)
        
        # 只有提取成功且长度对得上的才保留
        if data_arr is not None and len(data_arr) == total_cells:
            # print(f"   捕获参数: {keyword}") # 减少刷屏
            extracted_data[keyword] = data_arr

    if not extracted_data:
        print("未找到任何有效数据！请检查文件内容。")
        sys.exit(1)

    # 4. 写入 CSV
    print(f"正在写入: {OUTPUT_FILE_PATH}")
    
    param_names = list(extracted_data.keys())
    headers = ['I', 'J', 'K'] + param_names
    
    try:
        # 确保输出目录存在
        os.makedirs(os.path.dirname(OUTPUT_FILE_PATH), exist_ok=True)

        with open(OUTPUT_FILE_PATH, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            
            idx = 0
            for k in range(1, nz + 1):
                for j in range(1, ny + 1):
                    for i in range(1, nx + 1):
                        row = [i, j, k]
                        for param in param_names:
                            val = extracted_data[param][idx]
                            # 简单的格式化，减少文件大小
                            if isinstance(val, (float, np.floating)):
                                row.append(f"{val:.5f}")
                            else:
                                row.append(val)
                        writer.writerow(row)
                        idx += 1
                        
        print(f"完成！共导出 {len(param_names)} 个参数。")
        print(f"   导出列表: {', '.join(param_names)}")
        
    except Exception as e:
        print(f"写入失败: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()

# ==============================================================================
# [新增模块] 硫沉积计算数据接口 (Sulfur Deposition Interface)
# 这是一个为后续计算准备的辅助函数，您可以在硫沉积脚本中直接 import 这个函数
# ==============================================================================

def load_simulation_results(csv_path=OUTPUT_FILE_PATH):
    """
    读取提取出的 CSV 文件，并将其转换为字典形式的 Numpy 数组。
    供硫沉积计算模块直接调用。
    """
    print(f"\n[接口] 正在加载模拟结果数据: {csv_path}")
    
    if not os.path.exists(csv_path):
        print(f"[接口错误] 找不到数据文件: {csv_path}")
        return None

    data_store = {}
    
    try:
        with open(csv_path, 'r') as f:
            reader = csv.DictReader(f)
            
            if not reader.fieldnames:
                return None
            
            for field in reader.fieldnames:
                data_store[field] = []
            
            for row in reader:
                for field in reader.fieldnames:
                    try:
                        val = float(row[field])
                    except ValueError:
                        val = 0.0
                    data_store[field].append(val)
        
        for key in data_store:
            data_store[key] = np.array(data_store[key])
            
        print(f"[接口] 数据加载成功。")
        print(f"       可用参数: {list(data_store.keys())}")
        print(f"       网格数量: {len(data_store['I'])}")
        
        return data_store

    except Exception as e:
        print(f"[接口异常] 加载失败: {e}")
        return None