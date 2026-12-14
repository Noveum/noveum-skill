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


def test_directory_links_and_images():
    manifest = json.loads((BUNDLE / ".claude-plugin/plugin.json").read_text())
    readme = (BUNDLE / "README.md").read_text()
    for key in ("documentationUrl", "supportUrl", "privacyPolicyUrl", "termsOfServiceUrl"):
        url = manifest[key]
        assert urlparse(url).scheme == "https"
        assert urlparse(url).hostname == "noveum.ai"
        assert f"]({url})" in readme

    images = re.findall(r"!\[[^\]]+\]\(([^)]+)\)", readme)
    assert manifest["icon"] in images
    icon = (BUNDLE / manifest["icon"]).resolve()
    assert icon.is_relative_to(BUNDLE) and icon.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    screenshots = [image for image in images if image != manifest["icon"]]
    assert screenshots
    for image in screenshots:
        assert image.startswith("https://noveum.ai/images/docs/product/")
