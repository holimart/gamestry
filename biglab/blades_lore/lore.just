# blades_lore recipes. Import next to the blades harness in a play dir's justfile:
#     import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/play.just'
#     import '/mnt/work4t/Projects/gamestry/biglab/blades_lore/lore.just'
# Lore data: $LORE_DIR (default ./lore). `just lore <cmd>` passes everything to the lore CLI.
# Needs `set positional-arguments` (play.just already sets it; otherwise set it in your justfile).

lore_py := env("LORE_PYTHON", "/mnt/work4t/Projects/gamestry/blades_mcp/.venv/bin/python")
lore_pkg := source_directory()
LORE_DIR := env("LORE_DIR", invocation_directory() / "lore")

# any lore command: just lore who "Marta Vell" | just lore help
lore *args:
    @LORE_DIR="{{LORE_DIR}}" PYTHONPATH="{{lore_pkg}}" "{{lore_py}}" -m blades_lore.cli "$@"
