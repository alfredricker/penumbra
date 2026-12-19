--!nonstrict
-- Bar button: opens the theme picker. The tooltip names the current theme.

local PANEL = "penumbra/picker:panel"

barWidget.setGlyph("palette")
barWidget.setTooltip("Themes")

local function refresh()
  noctalia.runAsync({ "penumbra", "current", "--json" }, function(res)
    if res.exitCode ~= 0 then
      barWidget.setTooltip("penumbra: " .. noctalia.string.trim(res.stderr))
      return
    end
    local cur = noctalia.json.decode(res.stdout)
    if cur then
      local rows = { { "Theme", tostring(cur.theme or "?") } }
      if cur.overridden and #cur.overridden > 0 then
        table.insert(rows, { "Changed", table.concat(cur.overridden, ", ") })
      end
      barWidget.setTooltip(rows)
    end
  end)
end

function update()
  noctalia.setUpdateInterval(60000)
  refresh()
end

function onClick()
  noctalia.togglePanel(PANEL)
end

-- The panel bumps this after every change.
noctalia.state.watch("penumbra.changed", function(_)
  refresh()
end)
