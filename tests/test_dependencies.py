import unittest

from contextforge.dependencies import related


class DependencyTests(unittest.TestCase):
    def test_python_import_forms_and_source_layout(self):
        pins = {"src/pkg/jobs/main.py": """
import application.service as svc, unknown
from .. import helper as renamed
from .utils import parse
from pkg.extra import child
from outside import *
"""}
        files = {"src/application/service.py", "src/pkg/helper.py", "src/pkg/jobs/utils.py",
                 "src/pkg/extra/child.py", "src/pkg/extra/__init__.py", "outside.py"}
        self.assertEqual(related(pins, files), [
            "src/application/service.py", "src/pkg/helper.py", "src/pkg/jobs/utils.py",
            "src/pkg/extra/child.py", "src/pkg/extra/__init__.py", "outside.py",
        ])

    def test_python_drafts_dynamic_imports_and_exclusions(self):
        pins = {"a.py": "from unfinished import (", "pkg/b.py": """
from ... import escape
import ignored, a
__import__('dynamic')
raise RuntimeError('Do not evaluate')
"""}
        self.assertEqual(related(pins, {"a.py", "escape.py", "dynamic.py"}), [])

    def test_luau_literal_imports(self):
        pins = {"src/runtime/status/wet.luau": """
local Entity = require("../Entity")
local Burning = require( './burning' )
local Types =
    require("@game/Shared/Types")
return require("./util")
"""}
        files = {"src/runtime/Entity.luau", "src/runtime/status/burning.luau",
                 "src/Shared/Types.luau", "src/runtime/status/util/init.lua"}
        self.assertEqual(related(pins, files), ["src/runtime/Entity.luau",
            "src/runtime/status/burning.luau", "src/Shared/Types.luau",
            "src/runtime/status/util/init.lua"])

    def test_only_eligible_literal_require_calls(self):
        pins = {"src/main.lua": """
-- require('./ignore')
--[=[ require('./ignore') ]=]
local documentation = [[ require('./ignore') ]]
local example = "require('./ignore')"
local other = `require('./ignore')`
require('../../escape')
require('@game/../outside')
require(child)
require('./ignore' .. suffix)
require('@lune/fs')
require('./private')
require('./real')
require('./real')
--[[ unfinished comment
require('./ignore')
""", "notes.md": "require('./outside')"}
        self.assertEqual(related(pins, {"outside.luau", "src/ignore.lua", "src/real.lua",
                                       "../escape.luau"}), ["src/real.lua"])
