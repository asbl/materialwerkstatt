-- HTML-Ausgabe: kurze Typst-Rohtexte ohne Typst-Code (z. B. typografische Anführungszeichen
-- `“`{=typst}) als Text übernehmen statt sie zu verwerfen. Echter Typst-Code bleibt draußen.
function RawInline(el)
  if el.format == "typst" and el.text ~= "" and not el.text:find("[#%[%]{}\\$<>]") and #el.text <= 40 then
    return pandoc.Str(el.text)
  end
end
