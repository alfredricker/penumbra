--!nonstrict
-- Penumbra theme picker. Everything goes through the penumbra CLI:
--   list <kind> --json, current --json, apply <theme>, set <component> <ref>, reset

local COMPONENTS = {
  -- list kind, component name (current/set), label, can be turned off.
  -- `machine`: this computer's choice, kept when the theme changes.
  { list = "palettes", key = "palette", label = "Colors" },
  { list = "wallpapers", key = "wallpaper", label = "Wallpaper" },
  { list = "fonts", key = "font", label = "Font", none = "System font" },
  { list = "bars", key = "bars", label = "Bar style", none = "Plain" },
  { list = "frames", key = "frame", label = "Windows", none = "Plain", machine = true },
}
local MODES = { { label = "Dark", value = "dark" }, { label = "Light", value = "light" }, { label = "Auto", value = "auto" } }
local TABS = { "Themes", "Customize" }

local CARD_W, PREVIEW_H = 260, 146
local CARD_H = PREVIEW_H + 84 -- preview, name, two lines of description
local LABEL_W = 96
local PAGE_SIZE = 4 -- themes per page (2 x 2)

-- A label in a fixed-width slot (labels don't take a width themselves).
local function fieldLabel(key, text)
  return ui.row({ key = key, width = LABEL_W }, {
    ui.label({ text = text, color = "on_surface_variant" }),
  })
end

local tab = 1
local page, pageChosen = 1, false
local themes, current, lists, sources = {}, {}, {}, {}
local busy, errorText = false, nil

local render, jumpToCurrent

local function trim(s)
  return noctalia.string.trim(s or "")
end

-- One call returns everything: {current, sources, themes, palettes, ...}.
-- (Noctalia allows a plugin 8 commands at once, and each is a Python start.)
local function loadAll()
  local ok = noctalia.runAsync({ "penumbra", "list", "all", "--json" }, function(res)
    if res.exitCode ~= 0 or res.timedOut then
      errorText = "penumbra list: " .. (res.timedOut and "timed out" or trim(res.stderr))
      render()
      return
    end
    local value, err = noctalia.json.decode(res.stdout)
    if value == nil then
      errorText = "penumbra gave bad JSON: " .. tostring(err)
    else
      if value.error then
        errorText = value.error
      end
      current, sources, themes = value.current or {}, value.sources or {}, value.themes or {}
      for _, c in ipairs(COMPONENTS) do
        lists[c.list] = value[c.list] or {}
      end
      if not pageChosen and #themes > 0 then
        pageChosen = true
        jumpToCurrent()
      end
    end
    render()
  end, 20000)
  if not ok then
    errorText = "Couldn't run penumbra (too many commands running?)"
  end
end

-- apply / set / reset, then reload what is shown.
local function run(args)
  if busy then
    return
  end
  busy, errorText = true, nil
  render()
  local argv = { "penumbra" }
  for _, a in ipairs(args) do
    table.insert(argv, a)
  end
  local started = noctalia.runAsync(argv, function(res)
    busy = false
    if res.exitCode ~= 0 or res.timedOut then
      errorText = res.timedOut and "penumbra timed out" or trim(res.stderr)
    end
    noctalia.state.set("penumbra.changed", noctalia.nowMs())
    loadAll()
    render()
  end, 60000)
  if not started then
    busy, errorText = false, "Couldn't run penumbra."
    render()
  end
end

local function isCurrent(value, item)
  return value ~= nil and value ~= "" and (value == item.id or value == item.ref)
end

-- Several sources: say where a theme or piece comes from.
local function manySources()
  local n = 0
  for _, s in ipairs(sources) do
    if s.exists then
      n += 1
    end
  end
  return n > 2 -- "local" is always there
end

local function preview(path, w, h)
  if type(path) == "string" then
    local hex = string.match(path, "^color:(#%x+)$")
    if hex then
      return ui.box({ width = w, height = h, radius = 12, fill = hex, border = "outline_variant", borderWidth = 1 })
    end
    if path ~= "" then
      return ui.image({ path = path, width = w, height = h, radius = 12, fit = "cover" })
    end
  end
  return ui.box({ width = w, height = h, radius = 12, fill = "surface_container_high" })
end

local function themeCard(t)
  local on = isCurrent(current.theme, t)
  local caption = tostring(t.description or "")
  if manySources() then
    caption = t.source .. (caption ~= "" and (" · " .. caption) or "")
  end
  return ui.column({
    key = "theme-" .. t.ref,
    width = CARD_W,
    gap = 6,
    padding = 7,
    radius = 18,
    fill = on and "primary_container" or "surface_container",
    border = on and "primary" or "outline_variant/0.5",
    borderWidth = on and 2 or 1,
    tooltip = on and "Current theme" or ("Switch to " .. tostring(t.name)),
    onClick = function()
      run({ "apply", t.id })
    end,
  }, {
    preview(t.preview, CARD_W - 14, PREVIEW_H),
    ui.column({ gap = 3, paddingH = 4, paddingV = 4, minHeight = 58 }, {
      ui.label({
        text = tostring(t.name or t.id),
        fontSize = 14,
        fontWeight = "bold",
        color = on and "on_primary_container" or "on_surface",
        maxLines = 1,
      }),
      ui.label({
        text = caption,
        fontSize = 11,
        maxLines = 2,
        color = on and "on_primary_container" or "on_surface_variant",
      }),
    }),
  })
end

local function pageCount()
  return math.max(1, math.ceil(#themes / PAGE_SIZE))
end

local function setPage(p)
  page = math.max(1, math.min(p, pageCount()))
end

-- First load: open on the page holding the current theme.
jumpToCurrent = function()
  for i, t in ipairs(themes) do
    if isCurrent(current.theme, t) then
      setPage(math.ceil(i / PAGE_SIZE))
      return
    end
  end
end

local function themesTab()
  setPage(page) -- the list may have shrunk
  local first = (page - 1) * PAGE_SIZE + 1
  local rows = {}
  for i = first, math.min(first + PAGE_SIZE - 1, #themes), 2 do
    local cells = { themeCard(themes[i]) }
    if themes[i + 1] and i + 1 < first + PAGE_SIZE then
      table.insert(cells, themeCard(themes[i + 1]))
    end
    table.insert(rows, ui.row({ key = "row-" .. i, gap = 12 }, cells))
  end
  if #themes == 0 then
    table.insert(rows, ui.label({ text = errorText and "" or "Loading themes...", color = "on_surface_variant" }))
  end
  -- Always as tall as a full page, so the panel doesn't jump on a short last page.
  local fullRows = math.max(1, math.min(math.ceil(#themes / 2), PAGE_SIZE / 2))
  local grid = ui.column({ key = "grid", gap = 12, minHeight = fullRows * CARD_H + (fullRows - 1) * 12 }, rows)
  local pages = pageCount()
  if pages <= 1 then
    return grid
  end
  return ui.column({ gap = 10 }, {
    grid,
    ui.row({ key = "pager", gap = 8, align = "center" }, {
      ui.label({
        text = string.format("%d themes", #themes),
        fontSize = 11,
        color = "on_surface_variant",
        flexGrow = 1,
      }),
      ui.button({
        key = "page-prev",
        glyph = "chevron-left",
        variant = "ghost",
        controlSize = "sm",
        tooltip = "Previous page",
        enabled = page > 1,
        onClick = function()
          setPage(page - 1)
          render()
        end,
      }),
      ui.label({ text = string.format("%d / %d", page, pages), fontSize = 12, color = "on_surface" }),
      ui.button({
        key = "page-next",
        glyph = "chevron-right",
        variant = "ghost",
        controlSize = "sm",
        tooltip = "Next page",
        enabled = page < pages,
        onClick = function()
          setPage(page + 1)
          render()
        end,
      }),
    }),
  })
end

local function componentRow(c)
  local items = lists[c.list] or {}
  local cur = current[c.key]
  local labels, refs, selected = {}, {}, nil
  if c.none then
    table.insert(labels, c.none)
    table.insert(refs, "none")
    if cur == nil or cur == "" then
      selected = 0
    end
  end
  for _, item in ipairs(items) do
    local label = tostring(item.name or item.id)
    if item.shadowed or manySources() then
      label = label .. "  (" .. item.source .. ")"
    end
    table.insert(labels, label)
    table.insert(refs, item.ref)
    if selected == nil and isCurrent(cur, item) then
      selected = #labels - 1 -- ui.select is 0-based
    end
  end
  -- Something not in the list, like a builtin palette: show it as it is.
  if selected == nil and cur ~= nil and cur ~= "" then
    table.insert(labels, 1, tostring(cur))
    table.insert(refs, 1, cur)
    selected = 0
  end
  local changed = c.machine and current.frame_changed == true
  for _, k in ipairs(current.overridden or {}) do
    if k == c.key then
      changed = true
    end
  end
  return ui.row({ key = "comp-" .. c.key, gap = 12, align = "center" }, {
    fieldLabel("label-" .. c.key, c.label),
    ui.select({
      key = "select-" .. c.key,
      options = labels,
      selectedIndex = selected or 0,
      placeholder = "Loading...",
      controlSize = "sm",
      flexGrow = 1,
      enabled = not busy and #labels > 0,
      onChange = function(index, _)
        local ref = refs[(tonumber(index) or 0) + 1]
        if ref ~= nil and ref ~= cur then
          run({ "set", c.key, ref })
        end
      end,
    }),
    ui.button({
      glyph = "arrow-back-up",
      variant = "ghost",
      controlSize = "sm",
      tooltip = c.machine and "Back to this computer's default" or "Back to the theme's choice",
      enabled = changed and not busy,
      onClick = function()
        run({ "reset", c.key })
      end,
    }),
  })
end

local function themeName()
  for _, t in ipairs(themes) do
    if isCurrent(current.theme, t) then
      return tostring(t.name)
    end
  end
  return tostring(current.theme or "")
end

local function customizeTab()
  local rows = {}
  local modeIndex = 0
  for i, m in ipairs(MODES) do
    if m.value == current.mode then
      modeIndex = i - 1
    end
  end
  table.insert(rows, ui.row({ key = "now", gap = 14, align = "center" }, {
    preview(current.wallpaper_file, 168, 94),
    ui.column({ gap = 4, flexGrow = 1 }, {
      ui.label({ text = "Changing", fontSize = 11, color = "on_surface_variant" }),
      ui.label({ text = themeName(), fontSize = 16, fontWeight = "bold", color = "on_surface" }),
      ui.label({
        text = "Pieces picked here stay until you reset or switch theme; Windows stays for good.",
        fontSize = 11,
        maxLines = 2,
        color = "on_surface_variant",
      }),
    }),
  }))
  table.insert(rows, ui.separator({ key = "sep" }))
  table.insert(rows, ui.row({ key = "mode", gap = 12, align = "center" }, {
    fieldLabel("label-mode", "Mode"),
    ui.segmented({
      key = "mode-seg",
      options = MODES,
      selectedIndex = modeIndex,
      enabled = not busy,
      onChange = function(index, value)
        local m = MODES[(tonumber(index) or -1) + 1]
        local mode = (value ~= nil and value ~= "") and value or (m and m.value)
        if mode ~= nil and mode ~= current.mode then
          run({ "set", "mode", mode })
        end
      end,
    }),
  }))
  for _, c in ipairs(COMPONENTS) do
    table.insert(rows, componentRow(c))
  end
  local overridden = current.overridden or {}
  table.insert(rows, ui.separator({ key = "sep2" }))
  table.insert(rows, ui.row({ key = "foot", gap = 8, align = "center" }, {
    ui.label({
      text = #overridden > 0 and ("Changed: " .. table.concat(overridden, ", ")) or "Everything is the theme's choice.",
      fontSize = 11,
      color = "on_surface_variant",
      flexGrow = 1,
    }),
    ui.button({
      text = "Reset all",
      glyph = "restore",
      variant = "outline",
      controlSize = "sm",
      enabled = not busy and #overridden > 0,
      onClick = function()
        run({ "reset" })
      end,
    }),
  }))
  return ui.column({ gap = 10 }, rows)
end

render = function()
  panel.render(ui.column({ gap = 14 }, {
    ui.row({ align = "center", gap = 10 }, {
      ui.glyph({ name = "palette", size = 20, color = "primary" }),
      ui.label({ text = "Themes", fontSize = 17, fontWeight = "bold", color = "on_surface" }),
      ui.label({ text = busy and "Applying..." or "", fontSize = 12, color = "on_surface_variant", flexGrow = 1 }),
      ui.segmented({
        key = "tabs",
        options = TABS,
        selectedIndex = tab - 1,
        onChange = function(index, value)
          local nextTab = (tonumber(index) or -1) + 1
          if TABS[nextTab] ~= nil then
            tab = nextTab
          else
            for i, name in ipairs(TABS) do
              if name == value then
                tab = i
              end
            end
          end
          render()
        end,
      }),
      ui.button({
        glyph = "refresh",
        variant = "ghost",
        tooltip = "Reload",
        enabled = not busy,
        onClick = function()
          errorText = nil
          loadAll()
        end,
      }),
      ui.button({ glyph = "x", variant = "ghost", tooltip = "Close", onClick = function() panel.close() end }),
    }),
    ui.label({ text = errorText or "", visible = errorText ~= nil, color = "error", maxLines = 4, fontSize = 12 }),
    tab == 1 and themesTab() or customizeTab(),
  }))
end

function onOpen(_)
  pageChosen = false
  if not noctalia.commandExists("penumbra") then
    errorText = "penumbra is not on Noctalia's PATH."
  end
  render()
  loadAll()
end

function onClose() end

-- `noctalia msg plugin penumbra/picker:panel all tab customize` (or themes).
function onIpc(event, payload)
  if event == "tab" then
    tab = (string.lower(payload or "") == "customize") and 2 or 1
    render()
  end
end
