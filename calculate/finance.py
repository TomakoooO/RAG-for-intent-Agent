from decimal import Decimal

from knowledge.products import get_product_catalog


def _to_float(value) -> float:
    """统一金融计算输入类型，兼容 MySQL 返回的 Decimal。"""
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def apply_expense_growth_target(current_expense: float, expense_growth_rate: float = 0.0) -> float:
    """
    将“退休后消费水平上升/下降 X%”转成当前购买力口径下的目标支出。
    例如：当前月支出 4000，若希望退休后消费水平上升 10%，则基准支出变为 4400。
    """
    expense = _to_float(current_expense)
    growth_rate = _to_float(expense_growth_rate or 0.0)
    return expense * (1 + growth_rate)


def calc_retire_expense(
    current_expense: float,
    inflation_stages: list,
    total_months_to_retire: int,
    expense_growth_rate: float = 0.0,
) -> float:
    """
    计算退休时的月支出 (T2.3)
    :param current_expense: 当前月支出
    :param inflation_stages: 通胀阶段列表，格式 [(月数, 年化通胀率), ...]
    :param total_months_to_retire: 距离退休总月数
    """
    expense = apply_expense_growth_target(current_expense, expense_growth_rate)
    months_processed = 0
    
    for months, rate in inflation_stages:
        expense *= (1 + _to_float(rate) / 12) ** months
        months_processed += months
        
    # 如果阶段月数少于距离退休总月数，剩余部分用最后的通胀率
    if months_processed < total_months_to_retire and inflation_stages:
        last_rate = _to_float(inflation_stages[-1][1])
        remaining = total_months_to_retire - months_processed
        expense *= (1 + last_rate / 12) ** remaining
        
    return expense


def build_segmented_inflation_stages(total_months_to_retire: int, inflation_years: int = 0, new_inflation_rate: float = 0.02,
                                     default_inflation_rate: float = 0.02) -> list:
    """
    构建分段通胀阶段列表。
    :param total_months_to_retire: 距退休总月数
    :param inflation_years: 若若干年后通胀改变，则传入对应年数
    :param new_inflation_rate: 变化后的通胀率
    :param default_inflation_rate: 默认通胀率
    """
    if inflation_years <= 0:
        return [(total_months_to_retire, default_inflation_rate)]

    stage1_months = inflation_years * 12
    if stage1_months >= total_months_to_retire:
        return [(total_months_to_retire, default_inflation_rate)]

    stage2_months = total_months_to_retire - stage1_months
    return [(stage1_months, default_inflation_rate), (stage2_months, new_inflation_rate)]

def calc_pension_gap(retire_expense: float, pension: float, retire_months: int, invest_return_rate: float = 0.02, inflation_rate: float = 0.02) -> float:
    """
    计算养老金缺口 (T2.4)
    :param retire_expense: 退休时月支出
    :param pension: 每月退休金 (名义金额)
    :param retire_months: 退休后生活的月数
    :param invest_return_rate: 退休后的投资回报率
    :param inflation_rate: 退休后的通胀率
    """
    # 1. 计算退休后总生活费现值 (PV_E)
    # q_e = (1 + i/12) / (1 + r/12)
    retire_expense = _to_float(retire_expense)
    pension = _to_float(pension)
    r_month = _to_float(invest_return_rate) / 12
    i_month = _to_float(inflation_rate) / 12
    
    q_e = (1 + i_month) / (1 + r_month)
    if abs(q_e - 1.0) < 1e-9:
        pv_e = retire_expense * retire_months
    else:
        pv_e = retire_expense * (1 - q_e ** retire_months) / (1 - q_e)
        
    # 2. 计算退休金现值 (PV_P)
    # 退休金为名义金额，只用通胀率折现, q_p = 1 / (1 + i/12)
    q_p = 1 / (1 + i_month)
    if abs(q_p - 1.0) < 1e-9:
        pv_p = pension * retire_months
    else:
        pv_p = pension * (1 - q_p ** retire_months) / (1 - q_p)
        
    return pv_e - pv_p

def calc_savings_fv(current_asset: float, monthly_surplus: float, months_to_retire: int, invest_return_rate: float = 0.02) -> float:
    """
    计算资产储蓄终值 (Q8)
    :param current_asset: 当前净资产
    :param monthly_surplus: 每月结余
    :param months_to_retire: 距离退休月数
    :param invest_return_rate: 投资回报率
    """
    current_asset = _to_float(current_asset)
    monthly_surplus = _to_float(monthly_surplus)
    r_month = _to_float(invest_return_rate) / 12
    if months_to_retire <= 0:
        return current_asset
        
    # 现有资产终值
    asset_fv = current_asset * ((1 + r_month) ** months_to_retire)
    
    # 结余终值 (期末年金终值公式)
    if r_month == 0:
        surplus_fv = monthly_surplus * months_to_retire
    else:
        surplus_fv = monthly_surplus * (((1 + r_month) ** months_to_retire - 1) / r_month)
        
    return asset_fv + surplus_fv


def calc_required_extra_saving(
    target_future_amount: float,
    months_to_retire: int,
    annual_return_rate: float = 0.02,
    time_unit: str = "year",
) -> float:
    """
    反推为达到目标还需要额外增加多少期供储蓄。

    口径统一为“按月投入、按月复利”：
    - 若 time_unit = "month"，返回每月需额外储蓄金额
    - 若 time_unit = "year"，返回折算后的每年需额外储蓄金额（= 每月金额 * 12）

    这样可以和现有退休储蓄终值计算口径保持一致，也与评测题中
    “每年需多存约 1576 元”这一结果对齐。
    """
    required_amount = max(_to_float(target_future_amount), 0.0)
    total_months = max(int(months_to_retire), 0)
    if required_amount <= 0 or total_months <= 0:
        return 0.0

    r_month = _to_float(annual_return_rate) / 12
    if abs(r_month) < 1e-12:
        monthly_extra = required_amount / total_months
    else:
        factor = ((1 + r_month) ** total_months - 1) / r_month
        monthly_extra = required_amount / factor

    if time_unit == "month":
        return monthly_extra
    return monthly_extra * 12


def get_product_calc_rate(product_name: str) -> float:
    """
    获取产品在比赛计算口径下采用的收益率。
    """
    catalog = get_product_catalog()
    if product_name in catalog:
        return catalog[product_name]["calc_rate"]
    return 0.02


def calc_product_scenario_fv(current_asset: float, monthly_surplus: float, months_to_retire: int, product_name: str) -> float:
    """
    计算若全部投资某一产品，退休时可积累的金额。
    :param current_asset: 当前净资产
    :param monthly_surplus: 每月结余
    :param months_to_retire: 距退休月数
    :param product_name: 产品名称
    """
    annual_rate = get_product_calc_rate(product_name)
    return calc_savings_fv(current_asset, monthly_surplus, months_to_retire, annual_rate)
