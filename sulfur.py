import os
import sys
from dataclasses import dataclass
from typing import Dict, Sequence

import numpy as np
import pandas as pd


# ==============================================================================
# 配置区域
# ==============================================================================

# 输入/输出路径，优先使用 workflow.py 传入的环境变量，其次使用默认硬编码路径
DEFAULT_INPUT_CSV = os.getenv(
    "OPM_SULFUR_INPUT",
    "/Users/huangkai/Documents/Share/opm-data/spe1/case1outputs/SPE1_All_Params.csv",
)
DEFAULT_OUTPUT_CSV = os.getenv(
    "OPM_SULFUR_OUTPUT",
    "/Users/huangkai/Documents/Share/opm-data/spe1/case1outputs/SPE1_Updated_Static.csv",
)


@dataclass
class SulfurModelConfig:
    """硫沉积模型与数值离散的可调参数集合。"""

    # 反应项参数
    k_p: float = 1e-6          # 沉积速率系数
    k_d: float = 0.0           # 溶解/再迁移速率系数
    p_crit: float = 150.0      # 压力阈值 (bar 或 MPa，取决于数据单位)
    s_s_max: float = 0.2       # 固体硫体积分数上限

    # 空间扩散/平滑
    enable_diffusion: bool = False
    d_s: float = 0.0           # 有效扩散系数（已合并网格尺度）

    # 时间步长（与 workflow 的时间步可以不完全一致，这里用“日”为单位）
    dt_days: float = 30.0

    # 孔隙度与渗透率更新参数
    beta_phi: float = 0.5      # 硫含量对孔隙度影响系数
    gamma_k: float = 3.0       # Kozeny-Carman 指数

    # 数值下/上限，避免出现物理/数值奇异
    phi_min: float = 0.01
    phi_max: float = 0.4
    k_min: float = 1e-6
    k_max: float = 1e5


@dataclass
class SulfurState:
    """三维网格上的状态变量。所有数组形状均为 (nz, ny, nx)。"""

    pressure: np.ndarray
    sgas: np.ndarray
    poro: np.ndarray
    permx: np.ndarray
    permy: np.ndarray
    permz: np.ndarray
    sulfur_solid: np.ndarray  # S_s，固体硫体积分数

    # 可选：记录“上一步”的孔隙度和渗透率，用于相对更新
    poro_prev: np.ndarray
    permx_prev: np.ndarray
    permy_prev: np.ndarray
    permz_prev: np.ndarray


def _debug_print_range(name: str, arr: np.ndarray) -> None:
    arr_flat = arr.ravel()
    print(
        f"   [{name}] min={arr_flat.min():.4e}, "
        f"max={arr_flat.max():.4e}, mean={arr_flat.mean():.4e}"
    )


def load_input_data(path: str) -> pd.DataFrame:
    print("-" * 50)
    print("   [Sulfur] 启动硫沉积计算模块...")
    print(f"   [Sulfur] 读取输入: {path}")

    if not os.path.exists(path):
        print(f"   [Error] 找不到输入文件: {path}")
        sys.exit(1)

    df = pd.read_csv(path)

    required_cols = ["I", "J", "K", "PRESSURE", "SGAS", "PORO", "PERMX", "PERMY", "PERMZ"]
    for col in required_cols:
        if col not in df.columns:
            print(f"   [Error] 缺失关键列: {col}")
            sys.exit(1)

    # 若没有历史硫沉积列，则在后续步骤中自动初始化为 0
    if "S_SULFUR" not in df.columns:
        df["S_SULFUR"] = 0.0

    df_sorted = df.sort_values(by=["K", "J", "I"]).reset_index(drop=True)

    print(f"   [Sulfur] 总网格数: {len(df_sorted)}")
    return df_sorted


def infer_grid_shape(df: pd.DataFrame) -> Dict[str, int]:
    nx = int(df["I"].nunique())
    ny = int(df["J"].nunique())
    nz = int(df["K"].nunique())
    expected = nx * ny * nz
    if expected != len(df):
        print(
            f"   [Warning] 网格尺寸推断不一致: "
            f"NX={nx}, NY={ny}, NZ={nz}, NX*NY*NZ={expected}, Nrows={len(df)}"
        )
    print(f"   [Sulfur] 网格尺寸: NX={nx}, NY={ny}, NZ={nz}")
    return {"nx": nx, "ny": ny, "nz": nz}


def reshape_to_3d(
    df: pd.DataFrame, nx: int, ny: int, nz: int, fields: Sequence[str]
) -> Dict[str, np.ndarray]:
    reshaped: Dict[str, np.ndarray] = {}
    for name in fields:
        vals = df[name].to_numpy(dtype=float)
        try:
            reshaped[name] = vals.reshape((nz, ny, nx))
        except ValueError:
            print(f"   [Error] 无法按 (NZ,NY,NX)=({nz},{ny},{nx}) 重塑字段 {name}")
            sys.exit(1)
    return reshaped


def compute_laplacian_zero_flux(field: np.ndarray) -> np.ndarray:
    """简单的 3D 拉普拉斯算子，零通量边界（通过 edge padding 实现）。"""
    pad = np.pad(field, 1, mode="edge")
    center = pad[1:-1, 1:-1, 1:-1]
    lap = (
        pad[2:, 1:-1, 1:-1]
        + pad[:-2, 1:-1, 1:-1]
        + pad[1:-1, 2:, 1:-1]
        + pad[1:-1, :-2, 1:-1]
        + pad[1:-1, 1:-1, 2:]
        + pad[1:-1, 1:-1, :-2]
        - 6.0 * center
    )
    return lap


def build_state(df_sorted: pd.DataFrame, cfg: SulfurModelConfig) -> SulfurState:
    shape = infer_grid_shape(df_sorted)
    nx, ny, nz = shape["nx"], shape["ny"], shape["nz"]

    fields = reshape_to_3d(
        df_sorted,
        nx,
        ny,
        nz,
        ["PRESSURE", "SGAS", "PORO", "PERMX", "PERMY", "PERMZ", "S_SULFUR"],
    )

    pressure = fields["PRESSURE"]
    sgas = fields["SGAS"]
    poro = fields["PORO"]
    permx = fields["PERMX"]
    permy = fields["PERMY"]
    permz = fields["PERMZ"]
    sulfur_solid = fields["S_SULFUR"]

    print("   [Sulfur] 输入量纲统计:")
    _debug_print_range("PRESSURE", pressure)
    _debug_print_range("SGAS", sgas)
    _debug_print_range("PORO", poro)
    _debug_print_range("PERMX", permx)
    _debug_print_range("PERMY", permy)
    _debug_print_range("PERMZ", permz)
    _debug_print_range("S_SULFUR (prev)", sulfur_solid)

    return SulfurState(
        pressure=pressure,
        sgas=sgas,
        poro=poro.copy(),
        permx=permx.copy(),
        permy=permy.copy(),
        permz=permz.copy(),
        sulfur_solid=sulfur_solid.copy(),
        poro_prev=poro,
        permx_prev=permx,
        permy_prev=permy,
        permz_prev=permz,
    )


def step_sulfur_deposition(state: SulfurState, cfg: SulfurModelConfig) -> SulfurState:
    """执行一次显式时间步的硫沉积 + 孔隙度/渗透率更新。"""
    P = state.pressure
    Sg = state.sgas
    S_s = state.sulfur_solid

    # 反应项
    deltaP = np.maximum(P - cfg.p_crit, 0.0)
    R_precip = cfg.k_p * Sg * deltaP * (1.0 - S_s / max(cfg.s_s_max, 1e-8))
    R_diss = cfg.k_d * S_s

    R = R_precip - R_diss

    # 可选扩散/平滑项
    if cfg.enable_diffusion and cfg.d_s != 0.0:
        lap = compute_laplacian_zero_flux(S_s)
        R_total = R + cfg.d_s * lap
    else:
        R_total = R

    dt = cfg.dt_days
    S_s_new = S_s + dt * R_total
    S_s_new = np.clip(S_s_new, 0.0, cfg.s_s_max)

    # 孔隙度更新：基于“当前孔隙度”和新的硫体积分数做相对缩减
    phi_prev = state.poro_prev
    phi_new = phi_prev * (1.0 - cfg.beta_phi * S_s_new)
    phi_new = np.clip(phi_new, cfg.phi_min, cfg.phi_max)

    # 渗透率更新：Kozeny-Carman 型关系
    ratio = np.divide(
        phi_new,
        np.maximum(phi_prev, 1e-8),
    )
    factor = np.power(ratio, cfg.gamma_k)

    kx_prev = state.permx_prev
    ky_prev = state.permy_prev
    kz_prev = state.permz_prev

    kx_new = np.clip(kx_prev * factor, cfg.k_min, cfg.k_max)
    ky_new = np.clip(ky_prev * factor, cfg.k_min, cfg.k_max)
    kz_new = np.clip(kz_prev * factor, cfg.k_min, cfg.k_max)

    print("   [Sulfur] 更新后量纲统计:")
    _debug_print_range("S_SULFUR (new)", S_s_new)
    _debug_print_range("PORO (new)", phi_new)
    _debug_print_range("PERMX (new)", kx_new)
    _debug_print_range("PERMY (new)", ky_new)
    _debug_print_range("PERMZ (new)", kz_new)

    return SulfurState(
        pressure=P,
        sgas=Sg,
        poro=phi_new,
        permx=kx_new,
        permy=ky_new,
        permz=kz_new,
        sulfur_solid=S_s_new,
        poro_prev=phi_new,
        permx_prev=kx_new,
        permy_prev=ky_new,
        permz_prev=kz_new,
    )


def flatten_to_df(df_sorted: pd.DataFrame, state: SulfurState) -> pd.DataFrame:
    """将 3D 状态展平回 DataFrame，保留 I,J,K，并输出新的静态参数。"""
    n = len(df_sorted)
    poro_flat = state.poro.ravel()
    permx_flat = state.permx.ravel()
    permy_flat = state.permy.ravel()
    permz_flat = state.permz.ravel()
    sulfur_flat = state.sulfur_solid.ravel()

    if not (
        len(poro_flat)
        == len(permx_flat)
        == len(permy_flat)
        == len(permz_flat)
        == len(sulfur_flat)
        == n
    ):
        print("   [Error] 展平后的数组长度与 DataFrame 行数不一致")
        sys.exit(1)

    df_out = df_sorted[["I", "J", "K"]].copy()
    df_out["PORO"] = poro_flat
    df_out["PERMX"] = permx_flat
    df_out["PERMY"] = permy_flat
    df_out["PERMZ"] = permz_flat
    df_out["S_SULFUR"] = sulfur_flat

    # 适度四舍五入以减小文件体积
    df_out["PORO"] = df_out["PORO"].round(6)
    df_out["PERMX"] = df_out["PERMX"].round(4)
    df_out["PERMY"] = df_out["PERMY"].round(4)
    df_out["PERMZ"] = df_out["PERMZ"].round(4)
    df_out["S_SULFUR"] = df_out["S_SULFUR"].round(6)

    return df_out


def run_sulfur_model(
    input_csv_path: str = DEFAULT_INPUT_CSV,
    output_csv_path: str = DEFAULT_OUTPUT_CSV,
) -> bool:
    """
    主入口：读取提取结果 CSV，执行一次硫沉积时间步推进，并输出新的静态参数。
    """
    try:
        cfg = SulfurModelConfig()
        df_sorted = load_input_data(input_csv_path)
        state = build_state(df_sorted, cfg)
        new_state = step_sulfur_deposition(state, cfg)
        df_out = flatten_to_df(df_sorted, new_state)

        print(f"   [Sulfur] 正在保存计算结果至: {output_csv_path}")
        os.makedirs(os.path.dirname(output_csv_path), exist_ok=True)
        df_out.to_csv(output_csv_path, index=False)
        print(f"   [Sulfur] 保存成功。包含列: {list(df_out.columns)}")
        print("-" * 50)
        return True

    except Exception as e:
        print(f"   [Sulfur] 运行出错: {e}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    run_sulfur_model()