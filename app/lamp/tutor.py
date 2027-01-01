"""Checking copied-out work. Single-variable linear equations are checked exactly, line by line; anything else is
left to the language model (and said to be a guess)."""
import ast, re


def _eval(node, var, x):
    if isinstance(node, ast.Expression):
        return _eval(node.body, var, x)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name) and node.id == var:
        return x
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _eval(node.operand, var, x)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _eval(node.left, var, x), _eval(node.right, var, x)
        op = type(node.op)
        return a + b if op is ast.Add else a - b if op is ast.Sub else a * b if op is ast.Mult else a / b
    raise ValueError("not arithmetic")


def solve(line, var):
    """The x that satisfies a linear 'left = right' line, or None."""
    s = line.replace("−", "-").replace("×", "*").replace("÷", "/")
    s = s.split(":")[-1].strip().strip("$\\() .")
    if s.count("=") != 1 or len(s) > 80:
        return None
    s = re.sub(r"(\d|\))\s*(?=[a-z(])", r"\1*", s)
    try:
        left, right = (ast.parse(p.strip(), mode="eval") for p in s.split("="))
        f = lambda x: _eval(left, var, x) - _eval(right, var, x)
        f0, f1, f2 = f(0.0), f(1.0), f(2.0)
    except (SyntaxError, ValueError, ZeroDivisionError):
        return None
    if abs((f2 - f1) - (f1 - f0)) > 1e-9 or abs(f1 - f0) < 1e-12:
        return None
    return -f0 / (f1 - f0)


def check_linear(text):
    """-> a hint if the lines are a chain of linear equations in one letter, else None."""
    lines = [l.strip() for l in text.splitlines() if "=" in l]
    names = {m for l in lines for m in re.findall(r"(?<![A-Za-z])([a-z])(?![A-Za-z])", l.split(":")[-1])}
    if len(lines) < 2 or len(names) != 1:
        return None
    var = names.pop()
    roots = [solve(l, var) for l in lines]
    if any(r is None for r in roots):
        return None
    for i in range(1, len(roots)):
        if abs(roots[i] - roots[i - 1]) > 1e-6:
            clean = lambda l: l.split(":")[-1].strip()
            hint = "Look at how you went from %s to %s." % (clean(lines[i - 1]), clean(lines[i]))
            if re.search(r"[+-]", lines[i - 1].split("=")[0]):
                hint += " When you move a number to the other side of the equals sign, what has to happen to its sign?"
            return hint + " Try that step again."
    return "Each step follows from the one before. Nicely done. Can you check your answer by putting it back in?"
