local function current_directory(ctx)
  if not ctx.block_id then return end
  local terminal = "com.superlogical.terminal"
  local info = rex.block.call(terminal, "process", { block_id = ctx.block_id })
  local cwd = info and info.foreground and info.foreground.cwd
  if cwd and cwd ~= "" then return cwd end

  local pwd = rex.block.call(terminal, "pwd", { block_id = ctx.block_id })
  local path = pwd and pwd.pwd and pwd.pwd:match("^file://[^/]*(/.*)$")
  if path then
    return (path:gsub("%%(%x%x)", function(hex) return string.char(tonumber(hex, 16)) end))
  end
end

return function(config)
  rex.action{
    name = "rexume",
    title = "Rexume · Resume agent session",
    run = function(ctx)
      local _, err = rex.session.new_layer{
        bounds = { (1 - config.width) / 2, (1 - config.height) / 2, config.width, config.height },
        focus = true,
        layout = { block = {
          flavor = "com.superlogical.terminal.shell",
          label = "Rexume",
          options = {
            command = { config.python, "-I", config.script },
            cwd = current_directory(ctx),
          },
        } },
      }
      if err then error(tostring(err), 0) end
    end,
  }
  rex.bind(config.key, "rexume")
end
