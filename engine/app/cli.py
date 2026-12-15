import argparse
import json

from alembic import command
from alembic.config import Config

from app.connectors import record_publication
from app.ingestion import import_data, load_folders
from app.semantics import embed_context, publish_context


def publish_all():
    batches = import_data()
    contexts = []
    for batch in batches:
        contexts.append(publish_context(batch["id"]))
        if batch["imported"]:       # a load already in the store is refreshed, not published anew
            record_publication(contexts[-1], batch, "command line")
    return {"loads": [dict(as_of=str(b["as_of"]), label=b["label"], imported=b["imported"],
                           quality=b["quality"]) for b in batches],
            "context": contexts[-1]}


def index_context():
    """Embed the published context when an embedding model is configured. An unreachable
    model never fails an import: questions use keyword lookup until `make context` succeeds."""
    from app.ai import AzureModels
    from app.errors import ModelUnavailable

    model = AzureModels()
    if not model.embeddings_ready:
        return
    try:
        print(json.dumps(embed_context(model), indent=2))
    except ModelUnavailable as error:
        print(f"Context vectors not indexed: {error.message} Questions use keyword lookup "
              "until `make context` succeeds.")


def main():
    """Imports and catalogue publishing read the whole organisation, as a system actor."""
    from app.platform.actor import acting_as, system_actor

    with acting_as(system_actor("system:schedule")):
        run()


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("command",
                        choices=["bootstrap", "sample", "sample-if-missing", "import-data",
                                 "embed-context"])
    parser.add_argument("--scale", type=float, default=1.0)
    args = parser.parse_args()
    if args.command == "bootstrap":
        command.upgrade(Config("alembic.ini"), "head")
    if args.command == "sample" or (
            args.command in ("bootstrap", "sample-if-missing") and not load_folders()):
        from app.config import settings
        from scripts.sample_ledger import generate

        generate(settings().input_dir, args.scale)
        print("Sample ledger written. Every figure in it is generated.")
    if args.command in ("bootstrap", "import-data"):
        print(json.dumps(publish_all(), default=str, indent=2))
        index_context()
    if args.command == "embed-context":
        from app.ai import AzureModels

        print(json.dumps(embed_context(AzureModels()), indent=2))


if __name__ == "__main__":
    main()
