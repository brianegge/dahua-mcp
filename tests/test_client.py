import json
import ssl

import pytest
import yaml
from aiodahua import DahuaClient

from dahua_mcp.dahua_client import DahuaCamera
from dahua_mcp.dahua_client import DahuaCameraManager
from dahua_mcp.dahua_client import _find_cameras_config
from dahua_mcp.dahua_client import _load_cameras_file
from dahua_mcp.models import CameraConfig
from dahua_mcp.models import DahuaConfig


class TestLoadCamerasFile:
    def test_load_json(self, tmp_path):
        config = {
            "cameras": [
                {
                    "name": "test-cam",
                    "host": "192.168.1.100",
                    "username": "admin",
                    "password": "pass",
                }
            ]
        }
        f = tmp_path / "cameras.json"
        f.write_text(json.dumps(config))
        result = _load_cameras_file(str(f))
        assert result["cameras"][0]["name"] == "test-cam"

    def test_load_yaml(self, tmp_path):
        config = {
            "cameras": [
                {
                    "name": "test-cam",
                    "host": "192.168.1.100",
                    "username": "admin",
                    "password": "pass",
                }
            ]
        }
        f = tmp_path / "cameras.yaml"
        f.write_text(yaml.dump(config))
        result = _load_cameras_file(str(f))
        assert result["cameras"][0]["name"] == "test-cam"

    def test_load_yml_extension(self, tmp_path):
        config = {
            "cameras": [
                {
                    "name": "test-cam",
                    "host": "192.168.1.100",
                    "username": "admin",
                    "password": "pass",
                }
            ]
        }
        f = tmp_path / "cameras.yml"
        f.write_text(yaml.dump(config))
        result = _load_cameras_file(str(f))
        assert result["cameras"][0]["name"] == "test-cam"

    def test_load_unknown_extension_json(self, tmp_path):
        config = {
            "cameras": [{"name": "c", "host": "h", "username": "u", "password": "p"}]
        }
        f = tmp_path / "cameras.conf"
        f.write_text(json.dumps(config))
        result = _load_cameras_file(str(f))
        assert result["cameras"][0]["name"] == "c"

    def test_load_unknown_extension_yaml(self, tmp_path):
        config = {
            "cameras": [{"name": "c", "host": "h", "username": "u", "password": "p"}]
        }
        f = tmp_path / "cameras.conf"
        f.write_text(yaml.dump(config))
        result = _load_cameras_file(str(f))
        assert result["cameras"][0]["name"] == "c"

    def test_file_not_found(self):
        import pytest

        with pytest.raises(FileNotFoundError):
            _load_cameras_file("/nonexistent/path/cameras.json")


class TestFindCamerasConfig:
    def test_env_var_takes_priority(self, monkeypatch, tmp_path):
        custom = tmp_path / "custom.json"
        custom.write_text("{}")
        monkeypatch.setenv("DAHUA_CAMERAS_CONFIG", str(custom))
        assert _find_cameras_config() == str(custom)

    def test_finds_yaml_in_config_dir(self, monkeypatch, tmp_path):
        monkeypatch.delenv("DAHUA_CAMERAS_CONFIG", raising=False)
        config_dir = tmp_path / ".config" / "dahua-mcp"
        config_dir.mkdir(parents=True)
        (config_dir / "cameras.yaml").write_text("cameras: []")
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
        assert _find_cameras_config() == str(config_dir / "cameras.yaml")

    def test_finds_json_in_config_dir(self, monkeypatch, tmp_path):
        monkeypatch.delenv("DAHUA_CAMERAS_CONFIG", raising=False)
        config_dir = tmp_path / ".config" / "dahua-mcp"
        config_dir.mkdir(parents=True)
        (config_dir / "cameras.json").write_text('{"cameras": []}')
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
        assert _find_cameras_config() == str(config_dir / "cameras.json")

    def test_yaml_preferred_over_json(self, monkeypatch, tmp_path):
        monkeypatch.delenv("DAHUA_CAMERAS_CONFIG", raising=False)
        config_dir = tmp_path / ".config" / "dahua-mcp"
        config_dir.mkdir(parents=True)
        (config_dir / "cameras.yaml").write_text("cameras: []")
        (config_dir / "cameras.json").write_text('{"cameras": []}')
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
        assert _find_cameras_config() == str(config_dir / "cameras.yaml")

    def test_falls_back_to_cwd(self, monkeypatch, tmp_path):
        monkeypatch.delenv("DAHUA_CAMERAS_CONFIG", raising=False)
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
        assert _find_cameras_config() == "cameras.json"


class TestDahuaCameraManager:
    def _make_config(self):
        return DahuaConfig(
            cameras=[
                CameraConfig(
                    name="cam1",
                    host="192.168.1.10",
                    username="admin",
                    password="pass",
                ),
                CameraConfig(
                    name="cam2",
                    host="192.168.1.11",
                    username="admin",
                    password="pass",
                ),
            ]
        )

    def test_list_cameras(self):
        mgr = DahuaCameraManager(self._make_config())
        cameras = mgr.list_cameras()
        assert len(cameras) == 2
        assert cameras[0]["name"] == "cam1"
        assert cameras[1]["name"] == "cam2"
        # No credentials in output
        assert "username" not in cameras[0]
        assert "password" not in cameras[0]

    def test_get_camera(self):
        mgr = DahuaCameraManager(self._make_config())
        cam = mgr.get_camera("cam1")
        assert cam.config.host == "192.168.1.10"

    def test_get_camera_not_found(self):
        import pytest

        mgr = DahuaCameraManager(self._make_config())
        with pytest.raises(ValueError, match="Camera 'unknown' not found"):
            mgr.get_camera("unknown")

    def test_https_for_port_443(self):
        config = DahuaConfig(
            cameras=[
                CameraConfig(
                    name="secure",
                    host="192.168.1.10",
                    port=443,
                    username="admin",
                    password="pass",
                ),
            ]
        )
        mgr = DahuaCameraManager(config)
        cam = mgr.get_camera("secure")
        assert cam.base_url.startswith("https://")


class TestDahuaCameraAuthFallback:
    def _make_camera(self):
        config = CameraConfig(
            name="test-cam",
            host="192.168.1.100",
            username="admin",
            password="pass",
        )
        return DahuaCamera(config)

    @pytest.mark.asyncio
    async def test_wraps_an_aiodahua_client(self):
        """The transport is aiodahua's now, configured from CameraConfig."""
        cam = self._make_camera()
        assert isinstance(cam.client, DahuaClient)
        assert cam.client.host == "192.168.1.100"
        assert cam.base_url == "http://192.168.1.100:80"
        await cam.close()

    @pytest.mark.asyncio
    async def test_basic_auth_fallback_is_available(self):
        """The fallback this class used to implement lives in the library.

        Kept as a test here because losing it would silently break the devices
        that accept nothing but basic -- the reason it was written.
        """
        cam = self._make_camera()
        assert cam.client._basic_auth_fallback is True
        assert cam.client._use_basic_auth is False
        await cam.close()

    @pytest.mark.asyncio
    async def test_verify_ssl_is_passed_through(self):
        config = CameraConfig(
            name="nvr",
            host="192.168.1.4",
            port=443,
            username="admin",
            password="pass",
            verify_ssl=False,
        )
        cam = DahuaCamera(config)
        # An Amcrest NV4108E-HS redirects port 80 to a self-signed HTTPS
        # endpoint, so this is the difference between working and not.
        assert cam.client._ssl is False
        assert cam.base_url == "https://192.168.1.4:443"
        await cam.close()

    def _door_station(self, **kwargs):
        return CameraConfig(
            name="door",
            host="192.168.1.110",
            port=443,
            username="admin",
            password="pass",
            **kwargs,
        )

    @pytest.mark.parametrize("verify_ssl", [True, False])
    def test_ciphers_build_a_context_that_respects_verify_ssl(self, verify_ssl):
        """A VTO4202F-P-S3 only offers RSA key exchange."""
        config = self._door_station(ciphers="AES256-GCM-SHA384", verify_ssl=verify_ssl)
        context = DahuaCamera(config).client._ssl
        assert "AES256-GCM-SHA384" in {c["name"] for c in context.get_ciphers()}
        assert context.check_hostname is verify_ssl
        assert (context.verify_mode is ssl.CERT_REQUIRED) is verify_ssl

    def test_unusable_ciphers_are_rejected_without_leaking_the_password(self):
        with pytest.raises(ValueError, match="not a usable OpenSSL cipher") as excinfo:
            self._door_station(ciphers="NOT-A-CIPHER")
        assert "pass" not in str(excinfo.value)

    @pytest.mark.asyncio
    async def test_get_parsed_strips_the_table_prefix(self):
        """The MCP output shape predates aiodahua and has to survive it."""
        cam = self._make_camera()

        async def fake_get_text(endpoint):
            return "table.General.MachineName=front-door\r\nstatus.Foo=1"

        cam.client.async_get_text = fake_get_text
        assert await cam.get_parsed("configManager.cgi?action=getConfig") == {
            "General.MachineName": "front-door",
            "Foo": "1",
        }
        await cam.close()

    @pytest.mark.asyncio
    async def test_get_raw_returns_the_body_untouched(self):
        cam = self._make_camera()

        async def fake_get_text(endpoint):
            return "table.General.MachineName=front-door"

        cam.client.async_get_text = fake_get_text
        assert await cam.get_raw("x.cgi") == "table.General.MachineName=front-door"
        await cam.close()
