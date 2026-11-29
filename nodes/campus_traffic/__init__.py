from pathlib import Path
from cgraph.library import NodeCatalog

catalog = NodeCatalog(Path(__file__).parent)
catalog.refresh()
