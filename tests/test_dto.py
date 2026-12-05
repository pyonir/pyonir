from pyonir import Pyonir
from pyonir import PyonirDTO

def test_set_app(mock_app: Pyonir):
    dto = PyonirDTO()
    dto.set_app(mock_app)

    assert dto.pyonir_app is mock_app
    assert dto._pyonir_app is mock_app

def test_set_file_name():
    dto = PyonirDTO()
    dto.set_file_name("record.json")

    assert dto._file_name == "record.json"

