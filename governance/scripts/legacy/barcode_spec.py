# -*- coding: utf-8 -*-
"""商品条码规范 v1.0 · 校验位函数 + 四级准入（复用《商品条码规范》第3节）"""
import re

def check13(s):
    """EAN-13 GS1 mod-10 校验位：前12位加权和，校验位=(10-总%10)%10"""
    d = [int(c) for c in s]
    t = sum(d[0:12:2]) + 3 * sum(d[1:12:2])
    return (10 - t % 10) % 10 == d[12]

def check8(s):
    """EAN-8 GS1 mod-10 校验位"""
    d = [int(c) for c in s]
    t = 3 * sum(d[0:7:2]) + sum(d[1:7:2])
    return (10 - t % 10) % 10 == d[7]

def admit(bc):
    """四级准入 → (是否保留, 原因枚举)
    顺序对齐实测脚本：非数字 → 长度 → 校验位 → 000前缀。
    EAN-8 以原生8位保留，不升位。
    """
    bc = (bc or "").strip()
    if not bc.isdigit():
        return False, "NONDIGIT_REMOVE"
    if len(bc) == 13:
        if not check13(bc):
            return False, "E13_BADCHECK_REMOVE"
        if bc.startswith("000"):
            return False, "E13_OK_000_REMOVE"
        return True, "E13_OK_KEEP"
    if len(bc) == 8:
        if not check8(bc):
            return False, "E8_BADCHECK_REMOVE"
        if bc.startswith("000"):
            return False, "E8_OK_000_REMOVE"
        return True, "E8_OK_KEEP"
    return False, "BADLEN_REMOVE"

REASONS = ["E13_OK_KEEP","E13_BADCHECK_REMOVE","E13_OK_000_REMOVE",
           "E8_OK_KEEP","E8_BADCHECK_REMOVE","E8_OK_000_REMOVE",
           "NONDIGIT_REMOVE","BADLEN_REMOVE"]

def self_test():
    """GS1 官方样例自测：EAN-8 96385074 / EAN-13 6901234567892 均须通过"""
    assert check8("96385074") is True,  "GS1 EAN-8 样例未通过"
    assert check13("6901234567892") is True, "GS1 EAN-13 样例未通过"
    assert check8("96385075") is False, "EAN-8 反例应失败"
    assert check13("6901234567893") is False, "EAN-13 反例应失败"
    # 四级准入边界
    assert admit("0000002703101")[0] is False and admit("0000002703101")[1].startswith("E13")
    assert admit("X0811167020868") == (False, "NONDIGIT_REMOVE")
    assert admit("123") == (False, "BADLEN_REMOVE")
    assert admit("90101212")[0] is True, "合法 EAN-8 应保留"
    return True
