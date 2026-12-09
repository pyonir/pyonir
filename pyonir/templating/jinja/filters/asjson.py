

def asjson(data: any, indent:int = 4, escaped: bool = False, with_props: dict = None):
    """converts data parameter into a json string. pyonir json_serial is used to convert non supported data types"""
    import html
    import json

    from pyonir.utils import json_serial
    d = json.dumps(data, indent=indent, default=lambda o: json_serial(o, with_props=with_props))
    if escaped: return html.escape(d)
    return d
