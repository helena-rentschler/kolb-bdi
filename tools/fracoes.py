"""Propriedades verificáveis de frações. Uma fração é uma string `"2/4"` (ou um inteiro)."""

import re
from fractions import Fraction
from math import gcd

from .check_test_case import PropertyCheck, TestCase

_FRACTION = re.compile(r"\s*(-?\d+)\s*(?:/\s*(\d+))?\s*")


def _parts(value: object) -> tuple[int, int]:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"fração inválida: {value!r}")
    match = _FRACTION.fullmatch(str(value))
    if match is None:
        raise ValueError(f"fração inválida: {value!r}")
    numerator, denominator = int(match[1]), int(match[2] or 1)
    if denominator == 0:
        raise ValueError(f"denominador zero: {value!r}")
    return numerator, denominator


def _fraction(case: TestCase, field: str) -> Fraction:
    return Fraction(*_parts(case[field]))


def _equivalent(case: TestCase) -> bool:
    return _fraction(case, "a") == _fraction(case, "b")


def _greater_than(case: TestCase) -> bool:
    return _fraction(case, "a") > _fraction(case, "b")


def _less_than(case: TestCase) -> bool:
    return _fraction(case, "a") < _fraction(case, "b")


def _sum_equals(case: TestCase) -> bool:
    return _fraction(case, "a") + _fraction(case, "b") == _fraction(case, "result")


def _difference_equals(case: TestCase) -> bool:
    return _fraction(case, "a") - _fraction(case, "b") == _fraction(case, "result")


def _simplified_form(case: TestCase) -> bool:
    numerator, denominator = _parts(case["simplified"])
    return gcd(numerator, denominator) == 1 and _fraction(case, "fraction") == Fraction(
        numerator, denominator
    )


CHECKS: dict[str, PropertyCheck] = {
    "equivalent": _equivalent,
    "greater_than": _greater_than,
    "less_than": _less_than,
    "sum_equals": _sum_equals,
    "difference_equals": _difference_equals,
    "simplified_form": _simplified_form,
}
