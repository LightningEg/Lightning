"""What Python raises when a .zip or .xlsx a person chose cannot be read: not a zip, cut short, damaged inside, locked
with a password, or packed in a way it does not know. Only the first is a `BadZipFile`."""
import zlib
from zipfile import BadZipFile

UNREADABLE_ZIP = (BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError)
