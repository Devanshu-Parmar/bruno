"""
BRUNO — Calculator Tool
Math calculations, equation solving, and evaluations using SymPy.
"""

import re
from typing import Dict, Any

from tools.base_tool import BaseTool


class CalculatorTool(BaseTool):
    name = "calculator"
    description = "Perform mathematical calculations, solve equations."
    category = "intelligence"
    actions = {
        "calculate": "Evaluate a math expression",
        "solve": "Solve an equation",
    }

    def calculate(self, expression: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        """Evaluate a mathematical expression."""
        expr = expression or query
        if not expr:
            return {"error": "No expression provided"}

        # Clean expression
        expr_clean = self._clean_expression(expr)

        try:
            from sympy import sympify, N
            from sympy.parsing.sympy_parser import (
                parse_expr,
                standard_transformations,
                implicit_multiplication_application,
            )

            transformations = standard_transformations + (
                implicit_multiplication_application,
            )

            parsed = parse_expr(expr_clean, transformations=transformations)
            result = N(parsed)

            # Format nicely
            result_float = float(result)
            if result_float == int(result_float):
                formatted = str(int(result_float))
            else:
                formatted = f"{result_float:.6g}"

            return {
                "expression": expr_clean,
                "result": formatted,
                "numeric": result_float,
                "formatted": f"{expr_clean} = {formatted}",
            }

        except ImportError:
            # Fallback to basic eval (safer subset)
            return self._basic_eval(expr_clean)
        except Exception as e:
            return {"error": f"Could not calculate: {e}", "expression": expr_clean}

    def solve(self, equation: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        """Solve an equation for x."""
        eq = equation or query
        if not eq:
            return {"error": "No equation provided"}

        try:
            from sympy import symbols, solve, Eq, sympify

            x = symbols('x')
            eq_clean = self._clean_expression(eq)

            if "=" in eq_clean:
                left, right = eq_clean.split("=", 1)
                equation_obj = Eq(sympify(left.strip()), sympify(right.strip()))
            else:
                equation_obj = sympify(eq_clean)

            solutions = solve(equation_obj, x)

            return {
                "equation": eq_clean,
                "solutions": [str(s) for s in solutions],
                "formatted": f"Solutions for {eq_clean}: {', '.join(str(s) for s in solutions)}",
            }
        except Exception as e:
            return {"error": f"Could not solve: {e}"}

    def _clean_expression(self, expr: str) -> str:
        """Clean a natural language math expression."""
        expr = expr.lower().strip()
        
        # Remove question words
        for phrase in [
            "what is", "what's", "calculate", "compute", 
            "how much is", "how much", "eval", "solve",
            "tell me", "can you", "please", "pls",
        ]:
            expr = expr.replace(phrase, "")
        expr = expr.strip()
        
        # Handle percentage patterns BEFORE stripping words
        # "15% of 1000" → "15/100*1000"
        percent_of = re.match(r'(\d+\.?\d*)\s*%\s*of\s*(\d+\.?\d*)', expr)
        if percent_of:
            return f"{percent_of.group(1)}/100*{percent_of.group(2)}"
        
        # "1000 + 15%" → "1000 + 1000*15/100" (percentage of previous number)
        percent_add = re.match(r'(\d+\.?\d*)\s*([+\-])\s*(\d+\.?\d*)\s*%', expr)
        if percent_add:
            base = percent_add.group(1)
            op = percent_add.group(2)
            pct = percent_add.group(3)
            return f"{base} {op} {base}*{pct}/100"
        
        # Simple "15%" → "15/100"
        expr = re.sub(r'(\d+\.?\d*)\s*%', r'\1/100', expr)
        
        # Replace words with operators
        replacements = {
            "plus": "+", "minus": "-", "times": "*", "multiplied by": "*",
            "divided by": "/", "over": "/", "to the power of": "**",
            "squared": "**2", "cubed": "**3", "×": "*", "÷": "/",
            "power": "**", "raised to": "**",
        }
        for word, op in replacements.items():
            expr = expr.replace(word, op)
        
        # Handle "x" as multiply ONLY between numbers: "3 x 4" → "3 * 4"
        expr = re.sub(r'(\d)\s*x\s*(\d)', r'\1*\2', expr)
        
        # Remove all non-math characters
        expr = re.sub(r'[^0-9+\-*/().^%\s]', '', expr).strip()
        expr = expr.replace("^", "**")
        
        return expr

    def _basic_eval(self, expr: str) -> Dict[str, Any]:
        """Basic safe eval fallback."""
        allowed = set("0123456789+-*/.()% ")
        if not all(c in allowed for c in expr):
            return {"error": "Expression contains invalid characters"}
        try:
            result = eval(expr, {"__builtins__": {}}, {})
            return {
                "expression": expr,
                "result": str(result),
                "numeric": float(result),
                "formatted": f"{expr} = {result}",
            }
        except Exception as e:
            return {"error": str(e)}