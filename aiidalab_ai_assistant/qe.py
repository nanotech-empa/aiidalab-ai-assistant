"""Read-only navigation and plugin guidance for the external Quantum ESPRESSO app."""

from importlib import metadata
from importlib.resources import files
from urllib.parse import quote

from .diagnostics import validate_identifier

QE_PROCESS_TYPE = "aiidalab_qe.workflows.QeAppWorkChain"
PAGES = {
    "wizard": "qe.ipynb",
    "history": "calculation_history.ipynb",
    "plugins": "plugin_manager.ipynb",
}


def qe_pages(directory):
    return {
        name: {"notebook": filename}
        for name, filename in PAGES.items()
        if (directory / filename).is_file()
    }


def qe_link(app, apps_url, page="wizard", identifier=""):
    from .operations import profile_name

    filename = app["workflow_pages"].get(page, {}).get("notebook")
    if page not in PAGES or filename != PAGES[page]:
        raise ValueError(f"The installed QE app has no {page!r} page.")
    url = f"{apps_url.rstrip('/')}/{quote(app['id'])}/{filename}"
    result = {
        "url": url,
        "message": "Open the page and return to this chat to continue.",
    }
    if not identifier:
        return result
    from aiida import orm

    if page != "wizard":
        raise ValueError("Choose the wizard to view a specific QE calculation.")
    profile_name()
    key = validate_identifier(identifier)
    node = orm.load_node(int(key) if key.isdecimal() else key)
    while isinstance(node, orm.ProcessNode):
        if isinstance(node, orm.WorkChainNode) and node.process_type == QE_PROCESS_TYPE:
            result.update(url=f"{url}?pk={node.pk}", workflow_pk=node.pk)
            return result
        node = node.caller
    raise ValueError("This node has no calling QE app workflow. Inspect it with AiiDA.")


def plugin_inventory():
    """Read registered extensions and store metadata without loading plugins."""
    registered = [
        {"id": ep.name, "package": ep.dist.name, "version": ep.dist.version}
        for ep in sorted(
            metadata.entry_points(group="aiidalab_qe.properties"), key=lambda e: e.name
        )
    ]
    result = {"registered": registered}
    try:
        from aiidalab_qe.plugins.registry import get_plugin_registry, get_plugin_status
    except ImportError:
        result["store_unavailable"] = "This QE installation has no readable store API."
        return result
    registry = get_plugin_registry()
    if registry.config_error:
        result["store_unavailable"] = registry.config_error
        return result
    catalog = []
    for name, plugin in registry.plugins.items():
        status = get_plugin_status(name, plugin, check_runtime=False)
        catalog.append(
            {
                "package": name,
                "title": plugin.title,
                "purpose": plugin.description,
                "installed_version": status.installed_version,
                "app_version_compatible": status.app_compatible,
                "package_version_compatible": (
                    status.plugin_compatible if status.installed_version else None
                ),
                "documentation": plugin.documentation,
            }
        )
    result["store"] = catalog
    return result


def qe_app_guide(apps, apps_url, identifier=""):
    guide = files("aiidalab_ai_assistant").joinpath("knowledge", "quantum-espresso.md")
    result = {"guide": guide.read_text(encoding="utf-8"), "pages": {}}
    matches = [app for app in apps if app.get("external_qe")]
    if len(matches) != 1:
        result["navigation_status"] = (
            "No QE app installation found."
            if not matches
            else "Multiple QE installations. Use open_app with the chosen app ID."
        )
        return result
    app = matches[0]
    result["app_id"] = app["id"]
    result["pages"] = {
        page: qe_link(app, apps_url, page)["url"] for page in app["workflow_pages"]
    }
    result["plugins"] = plugin_inventory()
    if identifier:
        try:
            result["calculation"] = qe_link(app, apps_url, identifier=identifier)
        except ValueError as exc:
            result["calculation_unavailable"] = str(exc)
    return result
