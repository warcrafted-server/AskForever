import pytest

from askforever.engine import guide as guide_module

_REAL_DATA_MARKERS = ('real_data', 'integration')


def pytest_configure(config):
    for marker in _REAL_DATA_MARKERS:
        config.addinivalue_line(
            'markers', f'{marker}: usa la carpeta de datos real del usuario')


@pytest.fixture(autouse=True)
def isolate_user_data_dir(monkeypatch, tmp_path, request):
    if any(request.node.get_closest_marker(name) for name in _REAL_DATA_MARKERS):
        return
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'localappdata'))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'xdg-data'))


@pytest.fixture(autouse=True)
def isolate_user_guide_patch(monkeypatch, tmp_path):
    monkeypatch.setattr(
        guide_module, 'patch_guide_path', lambda: tmp_path / 'guide-patch.json')


@pytest.fixture(autouse=True)
def not_wayland(monkeypatch):
    """Los tests no dependen de la sesión gráfica del equipo (captura por portal)."""
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
