import math


def _normalize_gender(gender: str) -> str:
    normalized = (gender or "").strip().upper()
    if normalized in {"M", "MALE", "男"}:
        return "男"
    if normalized in {"F", "FEMALE", "女"}:
        return "女"
    return "男"


def calc_retirement(age: int, gender: str, is_cadre: bool = True):
    """
    推算退休年龄和距离退休月数 (T2.1)
    :param age: 当前年龄 (基于 2025-03-31)
    :param gender: 性别 ('男' 或 '女')
    :param is_cadre: 是否干部 (默认 True)
    :return: 字典，包含最终退休年龄(年/月)、延迟月数和距离现在的月数
    """
    # 假设生日为 2025 - age 年 3 月 31 日
    birth_year = 2025 - age
    birth_month = 3
    
    gender = _normalize_gender(gender)

    # 1. 确定原法定退休年龄
    if gender == '男':
        orig_retire_age = 60
    else:
        orig_retire_age = 55 if is_cadre else 50
        
    orig_retire_year = birth_year + orig_retire_age
    orig_retire_month = birth_month
    
    # 2. 计算原退休年月距离 2025年1月 的月数差（含2025-01这个月）
    months_diff = (orig_retire_year - 2025) * 12 + orig_retire_month
    
    # 3. 确定延迟月数
    if months_diff <= 0:
        delay_months = 0 # 2024年底前已退休，不延迟
    else:
        delay_months = math.ceil(months_diff / 4)
        delay_months = min(delay_months, 36) # 最多延迟36个月
        
    # 4. 计算最终退休年月
    final_retire_month_total = orig_retire_month + delay_months
    final_retire_year = orig_retire_year + (final_retire_month_total - 1) // 12
    final_retire_month = (final_retire_month_total - 1) % 12 + 1
    
    # 5. 计算距离现在 (2025-03) 的总月数
    total_months = (final_retire_year - 2025) * 12 + final_retire_month - 3
    if total_months < 0:
        total_months = 0
        
    final_age_years = orig_retire_age + delay_months // 12
    final_age_months = delay_months % 12
    
    return {
        "final_retire_age_years": final_age_years,
        "final_retire_age_months": final_age_months,
        "delay_months": delay_months,
        "months_to_retire": total_months
    }


def calc_retirement_info(age: int, gender: str, is_cadre: bool = True):
    """
    推算退休完整信息，供工具层和最终回答直接使用。
    :param age: 当前年龄
    :param gender: 性别
    :param is_cadre: 是否干部
    :return: 包含退休年龄、距离退休时间、展示文本等完整信息
    """
    res = calc_retirement(age, gender, is_cadre)
    months_to_retire = res["months_to_retire"]
    years_to_retire = months_to_retire // 12
    remain_months = months_to_retire % 12

    if remain_months > 0:
        display_text = f"{years_to_retire} 年 {remain_months} 个月"
    else:
        display_text = f"{years_to_retire} 年"

    return {
        **res,
        "years_to_retire": years_to_retire,
        "remain_months_to_retire": remain_months,
        "display_text": display_text,
    }
