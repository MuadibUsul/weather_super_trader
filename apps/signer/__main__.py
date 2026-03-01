from __future__ import annotations

import uvicorn

from apps.signer.app import create_app
from apps.signer.config import SignerSettings


def main() -> None:
    settings = SignerSettings()
    app = create_app(settings)
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()

