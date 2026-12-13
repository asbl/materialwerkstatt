-- Jede Zeile der Markdown-Liste ist eine Zelle, in Leserichtung angeordnet.
local function length(value, key, allow_em)
  local amount, unit = value:match("^(%d+[.,]?%d*)(%a+)$")
  if not amount or (unit ~= "mm" and unit ~= "cm" and unit ~= "pt" and not (allow_em and unit == "em")) then
    error(key .. " braucht einen Abstand in mm, cm oder pt" .. (allow_em and " oder em." or "."))
  end
  return amount:gsub(",", ".") .. unit
end

local function latex_grid(items, columns, horizontal, vertical, padding)
  local spec = "p{\\dimexpr(\\linewidth-" .. horizontal .. "*" .. (columns - 1) .. "-" .. padding .. "*2)/"
    .. columns .. "\\relax}"
  local specs = {}
  for i = 1, columns do
    specs[i] = spec
  end
  local edge = "@{\\hspace{" .. padding .. "}}"
  local lines = {"\\par\\noindent\\begin{tabular}{" .. edge
    .. table.concat(specs, "@{\\hspace{" .. horizontal .. "}}") .. edge .. "}"}
  local row = {}
  for i, item in ipairs(items) do
    row[#row + 1] = pandoc.write(pandoc.Pandoc(item), "latex"):gsub("%s+$", "")
    if i % columns == 0 or i == #items then
      lines[#lines + 1] = table.concat(row, " & ") .. (i < #items and " \\\\[" .. vertical .. "]" or "")
      row = {}
    end
  end
  lines[#lines + 1] = "\\end{tabular}\\par"
  return pandoc.RawBlock("latex", table.concat(lines, "\n"))
end

local function assignment_grid(element)
  local columns = tonumber(element.attributes.spalten or "2")
  if not columns or columns % 1 ~= 0 or columns < 1 or columns > 12 then
    error("Aufgabenraster: spalten muss eine ganze Zahl zwischen 1 und 12 sein.")
  end
  local list = element.content[1]
  if #element.content ~= 1 or list.t ~= "BulletList" then
    error("Aufgabenraster: Eine Markdown-Aufzählung mit einer Zelle pro Listeneintrag angeben.")
  end
  local horizontal = length(element.attributes.spaltenabstand or "2mm", "Aufgabenraster: spaltenabstand")
  local vertical = length(element.attributes.zeilenabstand or "2mm", "Aufgabenraster: zeilenabstand")
  local padding = length(element.attributes.seitenabstand or "0pt", "Aufgabenraster: seitenabstand")
  if FORMAT == "latex" or FORMAT == "beamer" then
    return latex_grid(list.content, columns, horizontal, vertical, padding)
  end
  if FORMAT == "typst" then
    local widths = string.rep("1fr, ", columns)
    local opening = padding == "0pt" and "" or ("#pad(x: " .. padding .. ")[\n")
    local blocks = pandoc.Blocks({pandoc.RawBlock("typst", opening .. "#grid(columns: (" .. widths
      .. "), column-gutter: " .. horizontal .. ", row-gutter: " .. vertical .. ",")})
    for _, item in ipairs(list.content) do
      blocks:insert(pandoc.RawBlock("typst", "["))
      blocks:extend(item)
      blocks:insert(pandoc.RawBlock("typst", "],"))
    end
    blocks:insert(pandoc.RawBlock("typst", padding == "0pt" and ")" or ")\n]"))
    return blocks
  end
  if FORMAT:match("html") then
    element.attributes.style = "display:grid;grid-template-columns:repeat(" .. columns .. ",minmax(0,1fr));gap:"
      .. vertical .. " " .. horizontal .. ";padding-inline:" .. padding
    local cells = pandoc.Blocks()
    for _, item in ipairs(list.content) do
      cells:insert(pandoc.Div(item))
    end
    element.content = cells
    return element
  end
end

local function typst_wrapper(opening, content, closing)
  local blocks = pandoc.Blocks({pandoc.RawBlock("typst", opening)})
  blocks:extend(content)
  blocks:insert(pandoc.RawBlock("typst", closing))
  return blocks
end

local STARS = 'text(font: "DejaVu Sans", fill: rgb("#303030"))[★]'
local CAN_DO = 'text(font: "DejaVu Sans", fill: rgb("#1e6b45"))[☺]'
local PRACTICE = 'text(font: "DejaVu Sans", fill: rgb("#b32632"))[☹]'

local function typography(options)
  local rules = {}
  for _, setting in ipairs({
    {"blockabstand", "#set block(spacing: %s)", true},
    {"absatzabstand", "#set par(spacing: %s)", true},
    {"zeilenabstand", "#set par(leading: %s)", true},
    {"schriftgroesse", "#set text(size: %s)", false},
    {"formelgroesse", "#show math.equation: set text(size: %s)", false},
  }) do
    local key, format, allow_em = table.unpack(setting)
    if options[key] ~= nil then
      local value = length(pandoc.utils.stringify(options[key]), key, allow_em)
      rules[#rules + 1] = format:format(value)
    end
  end
  if #rules > 0 then
    return pandoc.RawBlock("typst", table.concat(rules, "\n"))
  end
end

-- `diagnose-makros: true` im Frontmatter überlässt die Gestaltung der Diagnose-Blöcke
-- der Vorlage (diagnose_kompetenz, diagnose_uebung, diagnose_legende).
local template_macros = false

local function read_meta(meta)
  template_macros = meta["diagnose-makros"] == true
end

local function layout_div(element)
  local classes = element.classes
  if classes:includes("aufgabenraster") then
    return assignment_grid(element)
  end
  if classes:includes("satzwechsel") then
    if #element.content ~= 0 then
      error("Satzwechsel: Der Block muss leer sein.")
    end
    return FORMAT == "typst" and typography(element.attributes) or {}
  end
  if classes:includes("kompetenz") then
    local level = tonumber(element.attributes.stufe)
    if not level or level % 1 ~= 0 or level < 1 or level > 3 then
      error("Kompetenz: stufe muss 1, 2 oder 3 sein.")
    end
    if FORMAT == "typst" then
      if template_macros then
        return typst_wrapper("#diagnose_kompetenz(" .. level .. ")[", element.content, "]")
      end
      return typst_wrapper(
        '#block(width: 100%, above: 3pt, below: 2pt, fill: rgb("#e6f1ea"), radius: 1mm, inset: (x: 1.2mm, y: 0.8mm))[\n'
          .. '#set par(leading: 0.65em)\n#grid(columns: (11mm, 1fr, auto), gutter: 1mm, align: horizon, '
          .. STARS .. ' * ' .. level .. ', text(fill: rgb("#14452f"))[',
        element.content,
        '], box[#' .. CAN_DO .. ' ○ #h(2.5mm) #' .. PRACTICE .. ' ○])]'
      )
    end
    local blocks = pandoc.Blocks({pandoc.Para({pandoc.Strong({pandoc.Str("Stufe"), pandoc.Space(), pandoc.Str(tostring(level))})})})
    blocks:extend(element.content)
    blocks:insert(pandoc.Para({
      pandoc.Math("InlineMath", "\\square"), pandoc.Space(), pandoc.Str("Kann ich ·"),
      pandoc.Space(), pandoc.Math("InlineMath", "\\square"), pandoc.Space(), pandoc.Str("Übe ich noch"),
    }))
    return blocks
  end
  if classes:includes("uebungshinweis") then
    if FORMAT == "typst" then
      if template_macros then
        return typst_wrapper("#diagnose_uebung[", element.content, "]")
      end
      -- Der Hinweis steht rechts auf der Grundlinie der Überschrift. Der Null-Höhen-Block
      -- mit `place` verkürzt den Satzfluss nicht; `sticky` hält ihn beim folgenden Inhalt.
      return typst_wrapper(
        '#block(width: 100%, height: 0pt, above: 0pt, below: 0pt, sticky: true)[\n'
          .. '#place(bottom + right, dy: -10pt)[Üben:',
        element.content,
        ']]'
      )
    end
    local blocks = pandoc.Blocks({pandoc.Para({pandoc.Strong("Üben:")})})
    blocks:extend(element.content)
    return blocks
  end
  if classes:includes("kompetenz-legende") then
    if FORMAT == "typst" then
      if template_macros then
        return pandoc.RawBlock("typst", "#diagnose_legende()")
      end
      return pandoc.RawBlock("typst",
        '#block(width: 100%, fill: rgb("#faeeee"), radius: 1.5mm, inset: (x: 3mm, y: 2mm), below: 6pt)[\n'
          .. '#set par(leading: 0.65em)\n#let stern = ' .. STARS .. '\n'
          .. '#(stern * 1) Grundkompetenz #h(3mm) #(stern * 2) Weiter #h(3mm) #(stern * 3) Knifflig #h(1fr) #'
          .. CAN_DO .. ' Kann ich #h(3mm) #' .. PRACTICE .. ' Übe ich noch\n]'
      )
    end
    return pandoc.Para({pandoc.Str("1 Grundkompetenz · 2 Weiter · 3 Knifflig · Kann ich · Übe ich noch")})
  end
end

local function layout_document(document)
  if FORMAT == "latex" and document.meta.namenszeile == false then
    document.blocks:insert(1, pandoc.RawBlock("latex", "\\ifdefined\\loesungsdokument\\loesungsdokument\\fi"))
    return document
  end
  if FORMAT == "typst" then
    local block = typography(document.meta)
    if block then
      document.blocks:insert(1, block)
      return document
    end
  end
end

return {{Meta = read_meta}, {Div = layout_div}, {Pandoc = layout_document}}
