import json
import re
from pathlib import Path
from urllib.parse import urlparse


BUNDLE = Path(__file__).resolve().parents[1] / "plugins" / "noveum-ai"


def test_directory_uses_oauth_server_without_embedded_credentials():
    config = json.loads((BUNDLE / ".mcp.json").read_text())
    assert config["mcpServers"] == {
        "noveum": {"type": "http", "url": "https://noveum.ai/api/directory/mcp"}
    }


def test_directory_links_and_images_ship_with_the_plugin():
    manifest = json.loads((BUNDLE / ".claude-plugin/plugin.json").read_text())
    readme = (BUNDLE / "README.md").read_text()
    for key in ("documentationUrl", "supportUrl", "privacyPolicyUrl", "termsOfServiceUrl"):
        url = manifest[key]
        assert urlparse(url).scheme == "https"
        assert urlparse(url).hostname == "noveum.ai"
        assert f"]({url})" in readme

    images = re.findall(r"!\[[^\]]+\]\(([^)]+)\)", readme)
    assert manifest["icon"] in images
    for image in images:
        path = (BUNDLE / image).resolve()
        assert path.is_relative_to(BUNDLE) and path.is_file()
        assert path.read_bytes().startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))
