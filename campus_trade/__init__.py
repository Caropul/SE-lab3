"""Campus second-hand trading platform (desktop edition).

The package is organised in four layers:

``domain``
    Framework-free models, enumerations, validators and the product state
    machine.
``data``
    SQLite schema, connection management and repositories.
``services``
    Use cases, authorisation checks and transaction boundaries.
``ui``
    A Tkinter desktop client styled after the UML/mock-up designs.
"""

__version__ = "1.0.0"
