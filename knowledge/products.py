"""静态知识包：产品库与比赛计算口径。"""

PRODUCT_CATALOG = {
    "现金理财": {
        "risk_levels": ["R1"],
        "display_yield": "1.5%",
        "calc_rate": 0.015,
        "term": "灵活申赎",
    },
    "定期存款": {
        "risk_levels": ["R1"],
        "display_yield": "2.0%",
        "calc_rate": 0.02,
        "term": "5年",
    },
    "短债类产品": {
        "risk_levels": ["R2"],
        "display_yield": "2.1%-2.7%",
        "calc_rate": 0.024,
        "term": "2年",
    },
    "固收+产品": {
        "risk_levels": ["R3"],
        "display_yield": "0.5%-8.0%",
        "calc_rate": 0.0425,
        "term": "灵活申赎，建议持有2年以上",
    },
    "权益类产品": {
        "risk_levels": ["R4", "R5"],
        "display_yield": "-4.0%-16.0%",
        "calc_rate": 0.08,
        "term": "灵活申赎，建议持有5年以上",
    },
    "年金险": {
        "risk_levels": ["R1"],
        "display_yield": "IRR为2.5%",
        "calc_rate": 0.025,
        "term": "退休后起领，直至身故",
    },
}


def get_product_catalog() -> dict:
    """返回统一产品库。"""
    return PRODUCT_CATALOG
