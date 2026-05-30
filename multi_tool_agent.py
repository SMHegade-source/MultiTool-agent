import ast
import json
import math
import os
import re
import sys
import textwrap
import urllib.parse
import urllib.request

# Langsmith integration (optional)
try:
    from langsmith import Client, traceable
    LS_AVAILABLE = True
    ls_client = Client()
except Exception:
    # Fallback no-op decorator when langsmith isn't installed
    def traceable(fn):
        return fn

    LS_AVAILABLE = False
    ls_client = None


class ToolError(Exception):
    pass


@traceable
def safe_eval(expression: str) -> str:
    """Evaluate a math expression safely and return a string result."""
    expression = expression.strip()
    if not expression:
        raise ToolError("No expression provided for calculation.")

    allowed_names = {
        'sqrt': math.sqrt,
        'sin': math.sin,
        'cos': math.cos,
        'tan': math.tan,
        'log': math.log,
        'log10': math.log10,
        'exp': math.exp,
        'pow': pow,
        'abs': abs,
        'round': round,
    }

    class SafeEval(ast.NodeVisitor):
        def visit(self, node):
            if isinstance(node, ast.Expression):
                return self.visit(node.body)
            if isinstance(node, ast.Constant):
                if isinstance(node.value, (int, float)):
                    return node.value
                raise ToolError("Only numeric constants are allowed.")
            if isinstance(node, ast.BinOp):
                left = self.visit(node.left)
                right = self.visit(node.right)
                op = node.op
                if isinstance(op, ast.Add):
                    return left + right
                if isinstance(op, ast.Sub):
                    return left - right
                if isinstance(op, ast.Mult):
                    return left * right
                if isinstance(op, ast.Div):
                    return left / right
                if isinstance(op, ast.Pow):
                    return left ** right
                if isinstance(op, ast.Mod):
                    return left % right
                if isinstance(op, ast.FloorDiv):
                    return left // right
                raise ToolError(f"Operator {op.__class__.__name__} is not allowed.")
            if isinstance(node, ast.UnaryOp):
                operand = self.visit(node.operand)
                if isinstance(node.op, ast.UAdd):
                    return +operand
                if isinstance(node.op, ast.USub):
                    return -operand
                raise ToolError(f"Unary operator {node.op.__class__.__name__} is not allowed.")
            if isinstance(node, ast.Call):
                if not isinstance(node.func, ast.Name):
                    raise ToolError("Invalid function call.")
                func_name = node.func.id
                if func_name not in allowed_names:
                    raise ToolError(f"Function '{func_name}' is not allowed.")
                args = [self.visit(arg) for arg in node.args]
                return allowed_names[func_name](*args)
            raise ToolError(f"Unsupported expression element {node.__class__.__name__}.")

    expression = re.sub(r"[^0-9+\-*/().eE,\s^a-zA-Z]", "", expression)
    expression = expression.replace('^', '**')
    tree = ast.parse(expression, mode='eval')
    result = SafeEval().visit(tree)
    return f"{expression} = {result}"


def fetch_json(url: str, timeout: int = 10) -> dict:
    request = urllib.request.Request(url, headers={
        'User-Agent': 'MultiToolAgent/1.0',
        'Accept': 'application/json',
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read().decode('utf-8', errors='ignore')
    return json.loads(data)


@traceable
def weather_tool(query: str) -> str:
    city = query.strip()
    if not city:
        raise ToolError("Please provide a city or location for weather lookup.")
    encoded = urllib.parse.quote(city)
    geocode_url = f"https://geocoding-api.open-meteo.com/v1/search?name={encoded}&count=1"
    location_data = fetch_json(geocode_url)
    results = location_data.get('results')
    if not results:
        raise ToolError(f"No location found for '{city}'.")
    place = results[0]
    lat = place['latitude']
    lon = place['longitude']
    name = place.get('name', city)
    country = place.get('country', '')
    forecast_url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current_weather=true&timezone=auto"
    )
    weather_data = fetch_json(forecast_url)
    current = weather_data.get('current_weather')
    if not current:
        raise ToolError(f"Weather data unavailable for {name}.")
    return textwrap.dedent(
        f"""
        Current weather in {name}, {country}:
        Temperature: {current.get('temperature')} °C
        Wind speed: {current.get('windspeed')} km/h
        Wind direction: {current.get('winddirection')}°
        Weather code: {current.get('weathercode')}
        """
    ).strip()


@traceable
def web_search_tool(query: str, max_results: int = 5) -> str:
    query = query.strip()
    if not query:
        raise ToolError("Please provide a query for web search.")
    encoded = urllib.parse.quote_plus(query)
    url = f"https://duckduckgo.com/html/?q={encoded}"
    request = urllib.request.Request(url, headers={
        'User-Agent': 'MultiToolAgent/1.0',
    })
    with urllib.request.urlopen(request, timeout=10) as response:
        html = response.read().decode('utf-8', errors='ignore')
    results = []
    for href, title in re.findall(r'<a[^>]+href="(https?://[^"\s]+)"[^>]*>(.*?)</a>', html):
        if 'duckduckgo.com' in href:
            continue
        clean_title = re.sub('<[^>]+>', '', title).strip()
        if clean_title and len(results) < max_results:
            results.append((clean_title, href))
    if not results:
        raise ToolError("No search results found.")
    lines = [f"Top search results for: {query}"]
    for idx, (title, href) in enumerate(results, 1):
        lines.append(f"{idx}. {title}\n   {href}")
    return '\n'.join(lines)


@traceable
def read_file_tool(query: str) -> str:
    path = query.strip().strip('"')
    if not path:
        raise ToolError("Please provide a filename or path to read.")
    resolved = os.path.abspath(path)
    base = os.path.abspath(os.getcwd())
    if not resolved.startswith(base):
        raise ToolError("File reading is restricted to the current workspace.")
    if not os.path.exists(resolved):
        raise ToolError(f"File not found: {resolved}")
    if os.path.isdir(resolved):
        raise ToolError("The path is a directory, not a file.")
    with open(resolved, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read(5000)
    if len(content) >= 5000:
        content += "\n... (truncated)"
    return f"Contents of {resolved}:\n\n{content}"


@traceable
def choose_tool(user_input: str) -> tuple[str, str]:
    text = user_input.strip().lower()
    if not text:
        raise ToolError("Empty input provided.")
    if any(keyword in text for keyword in ["calculate", "what is", "what's", "solve", "plus", "minus", "times", "divided", "^", "**"]):
        expression = re.sub(r"^(calculate|what is|what's|solve)\s+", "", user_input, flags=re.I).strip()
        if not expression:
            raise ToolError("Provide a math expression after 'calculate'.")
        return 'calculator', expression
    if re.fullmatch(r"[0-9\s\d\.\+\-\*/\^\(\)]+", text):
        return 'calculator', user_input
    if any(keyword in text for keyword in ["weather", "temperature", "forecast", "rain", "sunny", "cloudy", "snow"]):
        target = re.sub(r"^.*?(weather|temperature|forecast)\s*(in)?\s*", "", user_input, flags=re.I).strip()
        return 'weather', target or user_input
    if any(keyword in text for keyword in ["search", "find", "look up", "who is", "what is", "where is", "latest", "news"]):
        return 'search', user_input
    if any(keyword in text for keyword in ["read", "open", "cat", "show file", "display file"]):
        path = re.sub(r"^(read|open|cat|show file|display file)\s+", "", user_input, flags=re.I).strip()
        return 'read', path
    if os.path.exists(user_input.strip()):
        return 'read', user_input
    return 'search', user_input


TOOL_HANDLERS = {
    'calculator': safe_eval,
    'weather': weather_tool,
    'search': web_search_tool,
    'read': read_file_tool,
}


@traceable
def handle_query(query: str) -> str:
    tool_name, tool_input = choose_tool(query)
    handler = TOOL_HANDLERS[tool_name]
    return handler(tool_input)


@traceable
def main() -> None:
    print("AI Multi-Tool Agent")
    print("Type 'exit' or 'quit' to stop.")
    while True:
        try:
            query = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            return
        if not query:
            continue
        if query.lower() in {'exit', 'quit'}:
            print("Goodbye!")
            return
        try:
            result = handle_query(query)
        except ToolError as exc:
            result = f"Error: {exc}"
        except Exception as exc:
            result = f"Unexpected error: {exc}"
        print(f"\nAgent:\n{result}")


if __name__ == '__main__':
    main()
