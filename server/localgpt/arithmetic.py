"""Local decimal arithmetic for research and chat; never executes supplied code."""
import ast
import json
import re
from decimal import Decimal, localcontext, InvalidOperation
from functools import lru_cache
from pint import UnitRegistry
from pint.errors import PintError

CONSTANTS = {'standard_months_per_year': 12, 'seconds_per_minute': 60,
             'minutes_per_hour': 60, 'seconds_per_hour': 3600, 'percent_denominator': 100}

@lru_cache(maxsize=1)
def registry():
    return UnitRegistry(non_int_type=Decimal)


def unit(value):
    if (not isinstance(value, str) or len(value) > 128 or
            not re.fullmatch(r'[\w\s*/^().+%°µμ-]*', value) or re.search(r'\d{4}', value)):
        raise ValueError('Use a short unit expression such as meter/second or kilowatt*hour')
    return registry().parse_units(value, as_delta=False)


def evaluate(expression, inputs, input_units=None):
    """Evaluate a small arithmetic expression using a fixed set of arithmetic operators."""
    if not isinstance(expression, str) or len(expression) > 1000:
        raise ValueError('Calculation expression is too large')
    try:
        tree = ast.parse(expression, mode='eval')
    except SyntaxError as exc:
        raise ValueError('Invalid arithmetic syntax') from exc
    if sum(1 for _ in ast.walk(tree)) > 150:
        raise ValueError('Calculation has too many operations')
    def number(value):
        if isinstance(value, bool):
            raise ValueError('Boolean is not a numeric input')
        result = Decimal(str(value))
        if not result.is_finite():
            raise ValueError('Calculation inputs must be finite')
        return result
    if any(name in CONSTANTS for name in inputs):
        raise ValueError('Standard conversion constants cannot be overridden')
    values = {name: number(value) for name, value in {**CONSTANTS, **inputs}.items()}
    if input_units is not None:
        if not isinstance(input_units, dict) or any(name not in inputs for name in input_units):
            raise ValueError('Every input_units entry must name an input')
        for name, units in input_units.items():
            values[name] = registry().Quantity(values[name], unit(units))
    def square_root(value):
        if not isinstance(value, Decimal) or value < 0:
            raise ValueError('sqrt needs a nonnegative decimal without units')
        return value.sqrt()

    def visit(node):
        # Recognize just this syntax. Never resolve a supplied function or attribute.
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'sqrt' and len(node.args) == 1 and not node.keywords):
            return square_root(visit(node.args[0]))
        if isinstance(node, ast.Expression): return visit(node.body)
        if isinstance(node, ast.Name) and node.id in values: return values[node.id]
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            # The AST's float has already rounded the original decimal literal.
            # Read its spelling so the calculator does not inherit binary-float
            # rounding or reject a finite Decimal merely because float overflowed.
            return number(ast.get_source_segment(expression, node) if isinstance(node.value, float) else node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return visit(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        if isinstance(node, ast.BinOp):
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Add): return left + right
            if isinstance(node.op, ast.Sub): return left - right
            if isinstance(node.op, ast.Mult): return left * right
            if isinstance(node.op, ast.Div): return left / right
            if isinstance(node.op, ast.Pow):
                exponent = right if isinstance(right, Decimal) else right.to('').magnitude
                if exponent == Decimal('0.5'):
                    return square_root(left)
                if exponent == exponent.to_integral_value() and abs(exponent) <= 10000:
                    return left ** int(exponent)
        raise ValueError('Use numeric inputs with +, -, *, /, integer powers or sqrt(x)')
    try:
        with localcontext() as context:
            context.prec = 40
            result = visit(tree)
            magnitude = result if isinstance(result, Decimal) else result.magnitude
            if not magnitude.is_finite(): raise ValueError('Non-finite calculation result')
            return result
    except (ArithmeticError, InvalidOperation, PintError) as exc:
        raise ValueError('Invalid arithmetic: ' + type(exc).__name__) from exc


async def calculate(expression, inputs=None, input_units=None, output_unit=None):
    """Native-tool adapter: calculations only, with a readable failure result."""
    try:
        if inputs is None: inputs = {}
        if not isinstance(inputs, dict) or len(inputs) > 32 or any(not isinstance(k, str) or not k.isidentifier() for k in inputs):
            raise ValueError('Provide at most 32 named numeric inputs')
        with localcontext() as context:
            context.prec = 40
            value = evaluate(expression, inputs, input_units)
            answer = {'expression': expression, 'inputs': inputs}
            if input_units is not None or output_unit is not None:
                original = registry().Quantity(value) if isinstance(value, Decimal) else value
                value = original.to(unit(output_unit)) if output_unit is not None else original.to_reduced_units()
                if not value.magnitude.is_finite(): raise ValueError('Non-finite unit conversion result')
                answer.update(input_units=input_units or {}, result=str(value.magnitude), unit=str(value.units))
                def display(quantity):
                    # A readable equation, while result retains full precision.
                    n = format(quantity.magnitude, '.12g')
                    if '.' in n and 'e' not in n.lower(): n = n.rstrip('0').rstrip('.')
                    return n + ' ' + str(quantity.units)
                answer['conversion_equation'] = display(original) + ' = ' + display(value)
                answer['dimensionality'] = str(value.dimensionality)
            else:
                answer['result'] = str(value)
        return json.dumps(answer)
    except (ValueError, TypeError, ArithmeticError, PintError) as exc:
        return json.dumps({'error': str(exc)})


async def convert_units(value, from_unit, to_unit):
    """Small native conversion contract; quantities remain checked internally."""
    return await calculate('quantity', {'quantity': value}, {'quantity': from_unit}, to_unit)
