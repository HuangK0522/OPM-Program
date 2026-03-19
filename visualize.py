import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import os
import matplotlib.colors as mcolors
import numpy as np

# ================= 配置区域 =================
INPUT_CSV = "/Users/huangkai/Documents/Share/opm-data/spe1/Modified_outputs/SPE1_All_Params.csv" 
OUTPUT_DIR = "/Users/huangkai/Documents/Share/opm-data/spe1/Modified_outputs/plots_v3_smart"
# ============================================

def get_smart_layers(all_layers):
    """
    根据要求筛选层：
    1. 若 k <= 3，全取
    2. 若 k > 3，取底层、顶层、中间层
    """
    n = len(all_layers)
    if n <= 3:
        return all_layers
    
    sorted_layers = sorted(all_layers)
    
    first = sorted_layers[0]            # 顶层
    last = sorted_layers[-1]            # 底层
    mid_idx = n // 2                    # 中间层索引
    mid = sorted_layers[mid_idx]
    
    return [first, mid, last]

def get_colormap(col_name):
    """
    根据物理含义自动分配颜色
    """
    col_upper = col_name.upper()
    if 'SWAT' in col_upper: return 'Blues'      # 水 -> 蓝
    if 'SGAS' in col_upper: return 'Oranges'    # 气 -> 橙
    if 'SOIL' in col_upper: return 'Greens'     # 油 -> 绿
    if 'PRESSURE' in col_upper: return 'viridis'# 压力 -> 翠绿紫色
    if 'RS' in col_upper: return 'plasma'       # 溶解气 -> 等离子色
    if 'PBUB' in col_upper: return 'magma'      # 泡点 -> 岩浆色
    if 'PORO' in col_upper: return 'gray'       # 孔隙 -> 灰
    if 'PERM' in col_upper: return 'cividis'    # 渗透率
    return 'inferno'                            # 默认 -> 烈焰色

def visualize_all_params():
    # 1. 读取数据
    print(f"📂 正在读取 CSV: {INPUT_CSV}")
    if not os.path.exists(INPUT_CSV):
        print("错误: 找不到 CSV 文件。请检查路径。")
        return

    try:
        df = pd.read_csv(INPUT_CSV)
    except Exception as e:
        print(f"读取 CSV 失败: {e}")
        return

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 2. 确定要画的层
    all_k = sorted(df['K'].unique())
    target_layers = get_smart_layers(all_k)
    n_subplots = len(target_layers)
    
    print(f"模型总层数: {len(all_k)}。")
    print(f"选定绘制层级: K={target_layers}")

    # 3. 确定要画的物理参数
    # 排除坐标列，剩下的都是物理量
    coord_cols = ['I', 'J', 'K']
    param_cols = [c for c in df.columns if c not in coord_cols]
    
    print(f"🔍 检测到 {len(param_cols)} 个物理参数: {param_cols}")

    # 4. 循环绘制每个参数
    for col_name in param_cols:
        print(f"   🎨 正在绘制: {col_name} ...")

        cmap_name = get_colormap(col_name)

        vmin = df[col_name].min()
        vmax = df[col_name].max()
        if vmin == vmax: vmax += 0.0001 # 防止报错

        # --- 创建画布 ---
        # 固定高度 5，宽度根据子图数量动态调整 (每个子图宽 5)
        fig, axes = plt.subplots(1, n_subplots, figsize=(5 * n_subplots, 5.5), constrained_layout=True)

        if n_subplots == 1:
            axes = [axes]

        for idx, k in enumerate(target_layers):
            ax = axes[idx]
            
            layer_data = df[df['K'] == k]
            
            try:
                matrix = layer_data.pivot(index='J', columns='I', values=col_name)
            except Exception as e:
                print(f"      Layer {k} 重塑失败: {e}")
                continue

            sns.heatmap(matrix, ax=ax, cmap=cmap_name, 
                        vmin=vmin, vmax=vmax,
                        annot=False, cbar=False, square=True)

            ax.set_title(f"Layer K={k} ({'Top' if idx==0 else 'Bottom' if idx==n_subplots-1 else 'Mid'})")
            ax.set_xlabel("I Index")
            
            # 只在第一张图显示 Y 轴标签
            if idx == 0:
                ax.set_ylabel("J Index")
            else:
                ax.set_ylabel("")
                ax.tick_params(left=False) # 隐藏刻度线
            
            ax.invert_yaxis()

        # --- 添加统一 Colorbar ---
        # 在画布右侧添加颜色条
        norm = mcolors.Normalize(vmin=vmin, vmax=vmax)
        sm = plt.cm.ScalarMappable(cmap=cmap_name, norm=norm)
        sm.set_array([])
        
        # 添加 Colorbar
        cbar = fig.colorbar(sm, ax=axes, orientation='vertical', fraction=0.05, pad=0.02)
        cbar.set_label(col_name)

        # --- 保存 ---
        output_filename = os.path.join(OUTPUT_DIR, f"{col_name}_Comparison.png")
        plt.suptitle(f"{col_name} Distribution", fontsize=14)
        plt.savefig(output_filename, dpi=150)
        plt.close() # 释放内存
        
    print(f"\n全部完成！图表已保存至: {OUTPUT_DIR}")

if __name__ == "__main__":
    visualize_all_params()