from pathlib import Path

from jinja2 import pass_context
from markupsafe import Markup


class ComponentRenderer:
    def __init__(self, env):
        self.env = env

    @pass_context
    def render(self, context, template_name, *args, **kwargs):
        name = Path(template_name).stem.replace('-','_').replace(' ','').lower()
        template = self.env.get_template(template_name)

        variables = context.get_all()
        variables = dict(variables)

        variables[f"{name}_args"] = args
        variables[name] = kwargs
        variables.update(kwargs)

        component_context = template.new_context(
            variables,
            shared=True,
        )

        return Markup(
            self.env.concat(
                template.root_render_func(component_context)
            )
        )