#!/bin/zsh -l
set -eu
cd -- "${0:A:h}"
exec uv run --locked slopepack studio "$@"
