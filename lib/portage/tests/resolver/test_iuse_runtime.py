# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

from _emerge.DepPriority import DepPriority
from _emerge.Package import Package
from _emerge.depgraph import depgraph
from portage.tests import TestCase
from portage.tests.resolver.ResolverPlayground import (
    ResolverPlayground,
    ResolverPlaygroundTestCase,
)
from portage.util.digraph import digraph


class IuseRuntimeTestCase(TestCase):
    """
    Runtime-switchable USE flags (IUSE_RUNTIME, GLEP 62).
    """

    foo = {
        "EAPI": "10-pre",
        "IUSE": "bar baz regular",
        "IUSE_RUNTIME": "bar baz",
        "RDEPEND": "bar? ( dev-libs/bar ) baz? ( dev-libs/baz )",
    }

    def testRuntimeUseUpdate(self):
        ebuilds = {
            "app-misc/foo-1": self.foo,
            "app-misc/qux-1": {"EAPI": "8", "RDEPEND": "app-misc/foo"},
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }
        installed = {
            "app-misc/foo-1": dict(self.foo, USE="baz"),
            "app-misc/qux-1": {"EAPI": "8", "RDEPEND": "app-misc/foo"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }
        world = ("app-misc/foo", "app-misc/qux")
        user_config = {"package.use": ("app-misc/foo bar",)}

        test_cases = (
            # Enabling bar and disabling baz needs no rebuild, only
            # dev-libs/bar and an update of the vdb.
            ResolverPlaygroundTestCase(
                ["@world"],
                options={"--update": True, "--deep": True, "--newuse": True},
                success=True,
                mergelist=["dev-libs/bar-1", "[runtime-use]app-misc/foo-1"],
            ),
            ResolverPlaygroundTestCase(
                ["@world"],
                options={
                    "--update": True,
                    "--deep": True,
                    "--reinstall": "changed-use",
                },
                success=True,
                mergelist=["dev-libs/bar-1", "[runtime-use]app-misc/foo-1"],
            ),
            # Like other USE changes, runtime-switchable flags are only
            # updated with --newuse or --changed-use.
            ResolverPlaygroundTestCase(
                ["@world"],
                options={"--update": True, "--deep": True},
                success=True,
                mergelist=[],
            ),
            # The dependencies of a pending update are pulled in even
            # when the installed package is too deep to be traversed.
            ResolverPlaygroundTestCase(
                ["app-misc/qux"],
                options={"--update": True, "--newuse": True, "--deep": 1},
                success=True,
                mergelist=["dev-libs/bar-1", "[runtime-use]app-misc/foo-1"],
            ),
            # Packages that are not part of the graph are left alone.
            ResolverPlaygroundTestCase(
                ["app-misc/qux"],
                options={"--update": True, "--newuse": True},
                success=True,
                mergelist=[],
            ),
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            installed=installed,
            world=world,
            user_config=user_config,
        )
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

    def testRuntimeUseTaskOrder(self):
        """
        An update task follows the update tasks of the installed packages
        that it depends on, and precedes those of the installed packages
        that depend on it.
        """
        graph = digraph()
        graph.add("lib", "foo", priority=DepPriority(runtime=True))
        updates = {"foo-task": ("foo", None), "lib-task": ("lib", None)}
        depgraph._add_runtime_use_tasks(graph, updates)
        self.assertIn("lib-task", graph.child_nodes("foo-task"))

    def testRuntimeUseCycle(self):
        """
        Update tasks of installed packages that depend on each other are
        all merged.
        """
        foo = dict(self.foo, RDEPEND="bar? ( dev-libs/lib[x] )")
        lib = {
            "EAPI": "10-pre",
            "IUSE": "x",
            "IUSE_RUNTIME": "x",
            "RDEPEND": "x? ( app-misc/foo[bar] )",
        }
        ebuilds = {"app-misc/foo-1": foo, "dev-libs/lib-1": lib}
        installed = {
            "app-misc/foo-1": dict(foo, USE=""),
            "dev-libs/lib-1": dict(lib, USE=""),
        }
        user_config = {"package.use": ("app-misc/foo bar", "dev-libs/lib x")}

        test_case = ResolverPlaygroundTestCase(
            ["@world"],
            options={"--update": True, "--deep": True, "--newuse": True},
            success=True,
            ambiguous_merge_order=True,
            mergelist=[
                (
                    "[runtime-use]app-misc/foo-1",
                    "[runtime-use]dev-libs/lib-1",
                ),
            ],
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            installed=installed,
            world=("app-misc/foo", "dev-libs/lib"),
            user_config=user_config,
        )
        try:
            playground.run_TestCase(test_case)
            self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

    def testRegularUseRebuild(self):
        """
        A change to a regular flag still triggers a rebuild, which also
        takes the runtime-switchable flags into account.
        """
        ebuilds = {
            "app-misc/foo-1": self.foo,
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }
        installed = {
            "app-misc/foo-1": dict(self.foo, USE="baz"),
            "dev-libs/baz-1": {"EAPI": "8"},
        }
        world = ("app-misc/foo",)
        user_config = {"package.use": ("app-misc/foo bar regular",)}

        test_cases = (
            ResolverPlaygroundTestCase(
                ["@world"],
                options={"--update": True, "--deep": True, "--newuse": True},
                success=True,
                mergelist=["dev-libs/bar-1", "app-misc/foo-1"],
            ),
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            installed=installed,
            world=world,
            user_config=user_config,
        )
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

    def testUseDependency(self):
        """
        USE dependencies on runtime-switchable flags are satisfied by an
        installed package once its flags are updated.
        """
        ebuilds = {
            "app-misc/foo-1": self.foo,
            "app-misc/qux-1": {"EAPI": "8", "RDEPEND": "app-misc/foo[bar]"},
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }
        installed = {
            "app-misc/foo-1": dict(self.foo, USE=""),
        }
        user_config = {"package.use": ("app-misc/foo bar",)}

        test_cases = (
            ResolverPlaygroundTestCase(
                ["app-misc/qux"],
                options={"--newuse": True},
                success=True,
                mergelist=[
                    "dev-libs/bar-1",
                    "[runtime-use]app-misc/foo-1",
                    "app-misc/qux-1",
                ],
            ),
            # Without updates of runtime-switchable flags, the installed
            # package has to be rebuilt.
            ResolverPlaygroundTestCase(
                ["app-misc/qux"],
                success=True,
                mergelist=["dev-libs/bar-1", "app-misc/foo-1", "app-misc/qux-1"],
            ),
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            installed=installed,
            user_config=user_config,
        )
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

    def testBinpkg(self):
        """
        Binary packages are used regardless of the values that their
        runtime-switchable flags were built with, and their dependencies
        follow the current configuration.
        """
        ebuilds = {
            "app-misc/foo-1": self.foo,
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }
        binpkgs = {
            "app-misc/foo-1": dict(self.foo, USE="baz"),
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }

        test_cases = (
            ResolverPlaygroundTestCase(
                ["app-misc/foo"],
                options={"--usepkg": True},
                success=True,
                mergelist=["[binary]dev-libs/bar-1", "[binary]app-misc/foo-1"],
            ),
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            binpkgs=binpkgs,
            user_config={"package.use": ("app-misc/foo bar",)},
        )
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

        # A difference in a regular flag still rejects the binary package.
        test_cases = (
            ResolverPlaygroundTestCase(
                ["app-misc/foo"],
                options={"--usepkg": True},
                success=True,
                mergelist=["[binary]dev-libs/bar-1", "app-misc/foo-1"],
            ),
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            binpkgs=binpkgs,
            user_config={"package.use": ("app-misc/foo bar regular",)},
        )
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

    def testUnsupportedEapi(self):
        """
        IUSE_RUNTIME is ignored in EAPIs that do not support it, so its
        flags behave like regular flags.
        """
        foo = dict(self.foo, EAPI="8")
        ebuilds = {
            "app-misc/foo-1": foo,
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }
        binpkgs = {
            "app-misc/foo-1": dict(foo, USE="baz"),
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }

        test_cases = (
            ResolverPlaygroundTestCase(
                ["app-misc/foo"],
                options={"--usepkg": True},
                success=True,
                mergelist=["[binary]dev-libs/bar-1", "app-misc/foo-1"],
            ),
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            binpkgs=binpkgs,
            user_config={"package.use": ("app-misc/foo bar",)},
        )
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

    def testRequiredUse(self):
        """
        Configured values of runtime-switchable flags that violate
        REQUIRED_USE are reported like those of an ebuild.
        """
        foo = dict(self.foo, REQUIRED_USE="?? ( bar baz )")
        ebuilds = {
            "app-misc/foo-1": foo,
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }
        binpkgs = {
            "app-misc/foo-1": dict(foo, USE="baz"),
            "dev-libs/bar-1": {"EAPI": "8"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }

        test_cases = (
            ResolverPlaygroundTestCase(
                ["app-misc/foo"],
                options={"--usepkgonly": True},
                success=False,
                required_use_unsatisfied=["app-misc/foo"],
            ),
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            binpkgs=binpkgs,
            user_config={"package.use": ("app-misc/foo bar baz",)},
        )
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

        # The same applies to an installed package, whose flags are only
        # taken from the configuration with --newuse or --changed-use. Its
        # ebuild is gone, so that it cannot be rebuilt instead.
        del ebuilds["app-misc/foo-1"]
        test_cases = (
            ResolverPlaygroundTestCase(
                ["@world"],
                options={"--update": True, "--deep": True, "--newuse": True},
                success=False,
                required_use_unsatisfied=["app-misc/foo"],
            ),
            ResolverPlaygroundTestCase(
                ["@world"],
                options={"--update": True, "--deep": True},
                success=True,
                mergelist=[],
            ),
        )

        playground = ResolverPlayground(
            ebuilds=ebuilds,
            installed={
                "app-misc/foo-1": dict(foo, USE="baz"),
                "dev-libs/baz-1": {"EAPI": "8"},
            },
            world=("app-misc/foo",),
            user_config={"package.use": ("app-misc/foo bar baz",)},
        )
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)
        finally:
            playground.cleanup()

    def testBuildTimeUse(self):
        """
        Runtime-switchable flags must not affect the build.
        """
        ebuilds = {
            "app-misc/foo-1": dict(self.foo, DEPEND="bar? ( dev-libs/bar )"),
            "app-misc/foo-2": dict(self.foo, IDEPEND="dev-libs/bar[baz?]"),
            "app-misc/foo-3": dict(self.foo, DEPEND="regular? ( dev-libs/bar )"),
            "app-misc/foo-4": dict(
                self.foo, SRC_URI="bar? ( https://example.org/bar.tar.gz )"
            ),
            "dev-libs/bar-1": {"EAPI": "8", "IUSE": "baz"},
            "dev-libs/baz-1": {"EAPI": "8"},
        }

        test_cases = (
            ResolverPlaygroundTestCase(
                ["=app-misc/foo-1"],
                success=False,
            ),
            ResolverPlaygroundTestCase(
                ["=app-misc/foo-2"],
                success=False,
            ),
            ResolverPlaygroundTestCase(
                ["=app-misc/foo-3"],
                success=True,
                mergelist=["app-misc/foo-3"],
            ),
        )

        playground = ResolverPlayground(ebuilds=ebuilds)
        try:
            for test_case in test_cases:
                playground.run_TestCase(test_case)
                self.assertEqual(test_case.test_success, True, test_case.fail_msg)

            # The resolver does not load SRC_URI, so check it the way
            # doebuild does.
            trees = playground.trees[playground.eroot]
            keys = list(Package.metadata_keys) + ["SRC_URI"]
            metadata = dict(
                zip(keys, trees["porttree"].dbapi.aux_get("app-misc/foo-4", keys))
            )
            pkg = Package(
                built=False,
                cpv="app-misc/foo-4",
                metadata=metadata,
                root_config=trees["root_config"],
                type_name="ebuild",
            )
            self.assertIn("IUSE_RUNTIME.invalid", pkg.invalid)
        finally:
            playground.cleanup()
