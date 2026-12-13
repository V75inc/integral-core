"""Review requested capabilities locally without installing, granting or running an App."""

import argparse
import json
from pathlib import Path

from app.exceptions import BadRequestError
from app.services.capability_audiences import CapabilityAudienceError
from app.services.operational_model_import import MAX_MANIFEST_BYTES
from app.services.profile_capability_review import ProfileCapabilityReview


def main():
    """Check one package and print its inert review summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--context", choices=("internal", "public"), required=True)
    parser.add_argument("--select", action="append", default=[])
    args = parser.parse_args()
    try:
        with args.manifest.open("rb") as stream:
            review = ProfileCapabilityReview.from_yaml(
                stream.read(MAX_MANIFEST_BYTES + 1)
            )
        print(json.dumps(review.plan(args.context, frozenset(args.select)), indent=2))
    except BadRequestError:
        parser.error("Malformed or oversized App manifest")
    except (CapabilityAudienceError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
