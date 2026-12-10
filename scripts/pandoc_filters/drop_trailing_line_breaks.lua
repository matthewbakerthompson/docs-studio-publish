--[[
Drop a hard line break that ends a paragraph or a list item.

Markdown writes a hard line break as two trailing spaces. One between two lines
of a paragraph is the author's -- an address, a verse -- and is kept. One at the
very end of a block separates nothing, and CommonMark ignores it for that reason.
Pandoc mostly does too, but not on a list item followed by another item:

    - Keep the gateway stateless.<two spaces>
    - Version the contract.

reads the first item as ending in a LineBreak. Word draws that break as an empty
line inside the item, and the governance corpus has hundreds of them, written
when such lines were run together into one paragraph and the breaks were what
put each one on a line of its own.

Every export of source markdown runs this filter (pandoc_source_command in
build_single_source_doc_system.py), so a change to what it does reaches the HTML
export too, and through it render_sha256.
]]

local function drop_trailing_line_breaks(block)
  local inlines = block.content
  if #inlines == 0 or inlines[#inlines].t ~= "LineBreak" then
    return nil
  end
  while #inlines > 0 and inlines[#inlines].t == "LineBreak" do
    inlines:remove(#inlines)
  end
  block.content = inlines
  return block
end

return {
  { Para = drop_trailing_line_breaks, Plain = drop_trailing_line_breaks },
}
