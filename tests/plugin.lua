local action, layer
rex = {
  action = function(spec) action = spec end,
  bind = function(key, name) assert(key == "cmd+shift+k" and name == action.name) end,
  block = { call = function(_, method)
    if method == "pwd" then return { pwd = "file:///tmp/sample%20project" } end
  end },
  session = { new_layer = function(spec) layer = spec end },
}
dofile("rexume.lua")({
  python = "/bin/python3", script = "/tmp/test picker.py",
  key = "cmd+shift+k", width = 0.65, height = 0.8,
})
action.run({ block_id = "a" })
local options = layer.layout.block.options
assert(options.cwd == "/tmp/sample project")
assert(options.command[2] == "-I" and options.command[3] == "/tmp/test picker.py")
assert(layer.focus and layer.bounds[3] == 0.65)
action.run({})
assert(layer.layout.block.options.cwd == nil)
