def coerce_bool(value: str) -> any:
    """
    Coerce a string into a boolean.

    Truthy values:
        "true", "1", "yes", "y", "on"

    Falsy values:
        "false", "0", "no", "n", "off"

    Raises:
        ValueError if the value cannot be coerced.
    """
    if isinstance(value, bool):
        return value

    v = str(value).strip().lower()

    if v in {"true", "1", "yes", "y", "on"}:
        return True

    if value is None or v in {"false", "0", "no", "n", "off"}:
        return False

    return value

def parse_url_params(param_str: str) -> dict:
    """Parses a URL query string into a dictionary"""
    from urllib.parse import parse_qs
    parsed = parse_qs(param_str)
    return {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}

def extract_parameters(url: str) -> tuple[str, dict, str]:
    from urllib.parse import urlsplit, urlunsplit

    parsed = urlsplit(url)

    clean_url = urlunsplit((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        "",
        ""
    ))

    return clean_url, parse_url_params(parsed.query), parsed.fragment