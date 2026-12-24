"""
alya_assist.py - small, local assistant features: a safe calculator and the daily briefing text.
"""
from __future__ import annotations

import ast
import datetime as dt
import math
import operator
import re

MAX_EXPRESSION = 200
MAX_EXPONENT = 1000


class CalcError(ValueError):
    """Spoken as it is."""


_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
           ast.FloorDiv: operator.floordiv}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"sqrt": math.sqrt, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil}
_CONSTS = {"pi": math.pi, "e": math.e}


def _eval(node, depth=0):
    if depth > 50:
        raise CalcError("That expression is too deeply nested.")
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left, right = _eval(node.left, depth + 1), _eval(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise CalcError("That exponent is too large.")
        return _BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand, depth + 1))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCS and not node.keywords):
        return _FUNCS[node.func.id](*[_eval(a, depth + 1) for a in node.args])
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    raise CalcError("I can only do basic arithmetic: + - * / % ^, brackets, sqrt, and percentages.")


def _normalise(expr: str) -> str:
    text = expr.strip().lower().replace("×", "*").replace("÷", "/").replace("^", "**")
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", r"(\1/100*\2)", text)
    return text


def calculate(expr: str):
    """Evaluate arithmetic safely. No names, calls or attributes except the listed functions."""
    if not expr or len(expr) > MAX_EXPRESSION:
        raise CalcError("Give me a shorter calculation.")
    try:
        tree = ast.parse(_normalise(expr), mode="eval")
        value = _eval(tree.body)
    except ZeroDivisionError:
        raise CalcError("You can't divide by zero.")
    except (SyntaxError, ValueError, OverflowError):
        raise CalcError("I couldn't work that out. Try something like 12 * (3 + 4).")
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return int(value)
        return round(value, 6)
    return value


def greeting(now: dt.datetime) -> str:
    if now.hour < 12:
        return "Good morning"
    if now.hour < 18:
        return "Good afternoon"
    return "Good evening"


def briefing_text(now: dt.datetime, reminders: list[str], todos: list[str], email_line: str | None) -> str:
    """Compose the daily briefing from data the caller already has. Nothing is invented."""
    parts = [f"{greeting(now)}. It's {now.strftime('%A, %B %d').replace(' 0', ' ')}."]
    if reminders:
        parts.append(f"You have {len(reminders)} reminder{'s' if len(reminders) != 1 else ''}: "
                     + "; ".join(reminders[:3]) + ".")
    else:
        parts.append("No reminders are waiting.")
    if todos:
        parts.append(f"{len(todos)} open to-do item{'s' if len(todos) != 1 else ''}: "
                     + "; ".join(todos[:3]) + ".")
    else:
        parts.append("Your to-do list is clear.")
    if email_line:
        parts.append(email_line)
    return " ".join(parts)
