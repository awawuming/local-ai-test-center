"""Out-of-tree adapters that connect the core project to peripheral tools.

Nothing in this package is imported by the core runtime. Adapters read the
structured result written by ``app.result_plugin`` and translate it into the
contracts expected by the peripheral projects.

Modules are imported explicitly (``integrations.report_adapter``) so that
``python -m integrations.report_adapter`` does not execute a module that the
package initializer already imported.
"""

__all__: list[str] = []
