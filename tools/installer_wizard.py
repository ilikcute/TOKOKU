"""
TOKOKU POS - CLIENT INSTALLER WIZARD (ALIAS / COMPATIBILITY WRAPPER)
File resmi telah berganti nama menjadi tools/client_installer_wizard.py
untuk simetri penamaan dengan tools/server_installer_wizard.py.
"""
from tools.client_installer_wizard import *  # noqa: F401, F403

if __name__ == "__main__":
    from tools.client_installer_wizard import InstallerWizard
    app = InstallerWizard()
    app.mainloop()
