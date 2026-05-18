import math

# 产品库定义
PRODUCTS = {
    "现金理财": {"rsk_lvl": 1, "return_rate": 0.015},
    "定期存款": {"rsk_lvl": 1, "return_rate": 0.020},
    "年金险": {"rsk_lvl": 1, "return_rate": 0.025},
    "短债类产品": {"rsk_lvl": 2, "return_rate": 0.024},  # 取 Q12 示例值
    "固收+产品": {"rsk_lvl": 3, "return_rate": 0.0425}, # 取 Q9/Q12 示例值
    "权益类产品": {"rsk_lvl": 4, "return_rate": 0.08}    # 示例均值
}

VOLATILITY_PRIORITY = {
    "现金理财": 1,
    "定期存款": 2,
    "年金险": 3,
    "短债类产品": 4,
    "固收+产品": 5,
    "权益类产品": 6,
}

def get_max_return_product(rsk_lvl: str):
    """
    获取风险承受范围内预期收益最大的产品 (Q12)
    :param rsk_lvl: 风险等级，如 'R3'
    """
    max_rsk_int = int(rsk_lvl.replace('R', ''))
    best_product = None
    max_return = -1
    
    for name, info in PRODUCTS.items():
        if info["rsk_lvl"] <= max_rsk_int and info["return_rate"] > max_return:
            max_return = info["return_rate"]
            best_product = name
            
    return best_product, max_return


def get_allowed_products(rsk_lvl: str) -> list[str]:
    max_rsk_int = int(rsk_lvl.replace('R', ''))
    allowed = []
    for name, info in PRODUCTS.items():
        if info["rsk_lvl"] <= max_rsk_int:
            allowed.append(name)
    return allowed


def choose_min_risk_feasible_product(product_fv_map: dict[str, float], gap: float) -> str:
    feasible = [
        product_name
        for product_name, fv in product_fv_map.items()
        if fv >= gap
    ]
    if not feasible:
        return ""
    feasible.sort(key=lambda name: (PRODUCTS[name]["rsk_lvl"], VOLATILITY_PRIORITY.get(name, 99), -PRODUCTS[name]["return_rate"]))
    return feasible[0]


def build_min_risk_allocation_plan(product_fv_map: dict[str, float], gap: float) -> dict:
    """
    生成“满足养老需求基础上最小化风险波动”的通用资产配置方案。

    规则：
    1. 若存在低波动产品本身就能覆盖缺口，直接 100% 配置到最低波动且可达标的产品。
    2. 若没有低波动产品单独达标，则沿用题面 Q13 的简化逻辑：
       以唯一可达标的高收益主力产品满足最低缺口，剩余部分配置现金理财和年金险。
    """
    main_product = choose_min_risk_feasible_product(product_fv_map, gap)
    if not main_product:
        main_product = max(product_fv_map.items(), key=lambda item: item[1])[0]
        return {"allocations": [(main_product, 100)]}

    # 若最低波动可达标产品已经是低风险产品，则直接全配到该产品，避免无意义加仓更高波动或重复产品。
    if PRODUCTS[main_product]["rsk_lvl"] <= 1:
        return {"allocations": [(main_product, 100)]}

    main_ratio = math.ceil((gap / product_fv_map[main_product]) * 100)
    remaining = max(0, 100 - main_ratio)
    allocations = [(main_product, main_ratio)]

    if remaining <= 0:
        return {"allocations": allocations}

    hedge_candidates = ["现金理财", "年金险", "定期存款", "短债类产品"]
    for hedge_product in hedge_candidates:
        if hedge_product == main_product:
            continue
        if hedge_product not in product_fv_map:
            continue
        if hedge_product == "现金理财":
            ratio = min(10, remaining)
        else:
            ratio = remaining
        if ratio > 0:
            allocations.append((hedge_product, ratio))
            remaining -= ratio
        if remaining <= 0:
            break

    if remaining > 0:
        allocations.append((main_product, remaining))

    return {"allocations": allocations}

def calc_asset_allocation_min_risk(gap: float, full_fv: float) -> dict:
    """
    计算满足养老需求且最小化风险波动的资产配置比例 (Q13)
    :param gap: 资金缺口
    :param full_fv: 如果全仓买主力产品能获得的储蓄终值
    :return: 字典，包含主力产品、现金理财和年金险的比例
    """
    if full_fv <= gap:
        # 如果全仓都不够，只能100%全仓
        return {"主力产品": 100, "现金理财": 0, "年金险": 0}
        
    # 主力比例向上取整
    main_ratio = math.ceil((gap / full_fv) * 100)
    
    # 剩余部分配置，按照题意：10% 现金理财，剩下年金险
    remaining = 100 - main_ratio
    cash_ratio = min(10, remaining)
    annuity_ratio = remaining - cash_ratio
    
    return {
        "主力产品": main_ratio,
        "现金理财": cash_ratio,
        "年金险": annuity_ratio
    }


def recommend_longevity_product(life_expectancy: int, base_life_expectancy: int = 80) -> str:
    """
    根据预期寿命变化推荐最可能增配的产品。
    对应 Q11：寿命延长时优先推荐年金险对冲长寿风险。
    """
    if life_expectancy > base_life_expectancy:
        return "年金险"
    return "现金理财"
