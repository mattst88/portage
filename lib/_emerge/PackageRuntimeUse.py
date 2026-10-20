# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

import logging
import os

import portage
from portage.exception import PortageException

from _emerge.AsynchronousTask import AsynchronousTask
from _emerge.emergelog import emergelog


class PackageRuntimeUse(AsynchronousTask):
    """
    Update the IUSE_RUNTIME flags of an installed package in the vdb,
    without rebuilding it.
    """

    __slots__ = ("pkg", "settings")

    def _start(self):
        pkg = self.pkg
        vardb = pkg.root_config.trees["vartree"].dbapi
        try:
            vardb.lock()
            try:
                if not vardb.cpv_exists(pkg.cpv):
                    # The package was uninstalled after the dependency calculation.
                    self.returncode = os.EX_OK
                    self._async_wait()
                    return
                (vdb_use,) = vardb.aux_get(pkg.cpv, ["USE"])
                vardb.aux_update(
                    pkg.cpv, {"USE": pkg.apply_runtime_use(vdb_use.split())}
                )
            finally:
                vardb.unlock()
        except (OSError, PortageException) as e:
            portage.util.writemsg_level(
                f"!!! Failed to update USE flags of {pkg.cpv}: {e}\n",
                level=logging.ERROR,
                noiselevel=-1,
            )
            self.returncode = 1
            self._async_wait()
            return

        emergelog(
            "notitles" not in self.settings.features,
            f" >>> runtime USE update success: {pkg.cpv}",
        )
        self.returncode = os.EX_OK
        self._async_wait()
