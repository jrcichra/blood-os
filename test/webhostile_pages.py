#!/usr/bin/env python3
# The hostile set of TASK28 point 1, made on the host before the machine boots:
# a table of 100,000 cells, 10,000 nested divs, 50,000 links, 5,000 inputs, one
# word of 1 MB, a sheet of 20,000 rules, 100,000 inline spans and 5,000 pictures
# by address. Every page stands a script that says it loaded beside a beginning
# a person can see, so the drive can tell a page that was cut from one that never
# came. Usage: python3 test/webhostile_pages.py DIR
import os
import sys

DIR = sys.argv[1] if len(sys.argv) > 1 else "test/web"
os.makedirs(DIR, exist_ok=True)


def page(name, head_extra, body):
    # The script stands first, so it runs and says it loaded before the layout
    # ever reaches the part of the page that is too big; the <p> below is the
    # beginning a person sees when the rest is cut.
    return (
        '<!doctype html>\n<html><head><meta charset="utf-8"><title>' + name + "</title>\n"
        '<script>console.log("' + name + ' loaded");</script>\n'
        + head_extra
        + '</head>\n<body>\n<p>' + name + ': the beginning of the page.</p>\n'
        + body
        + "</body></html>\n"
    )


def write(name, text):
    with open(os.path.join(DIR, name + ".html"), "w") as f:
        f.write(text)
    print(name + ".html", len(text), "bytes")


# 1. A table of 100,000 cells: one row, a hundred thousand cells in it.
write("hcells", page("hcells", "", "<table border=1>\n<tr>\n" + "<td>cell</td>\n" * 100000 + "</tr>\n</table>\n"))

# 2. 10,000 divs, each inside the one before it: the layout must walk that deep.
write("hnested", page("hnested", "", "<div>" * 10000 + "<p>the deep end of the page</p>" + "</div>" * 10000 + "\n"))

# 3. 50,000 links: every one a box and a fragment of the page.
write("hlinks", page("hlinks", "", "<a href=\"/x\">link</a> " * 50000 + "\n"))

# 4. 5,000 inputs: far past the field a page may hold.
write("hinputs", page("hinputs", "", "<label>a</label><input> " * 5000 + "\n"))

# 5. One word of 1 MB: a single run the layout must break and shape.
write("honeword", page("honeword", "", "<div>" + "a" * (1000 * 1000) + "</div>\n"))

# 6. A sheet of 20,000 rules: the cascade stands a computed style for each.
rules = "<style>\n" + "".join(".r%d{color:#%06x;margin:0}\n" % (i, (i * 2654435761) & 0xFFFFFF) for i in range(20000)) + "</style>\n"
used = "".join('<div class="r%d">rule</div>\n' % (i % 20000) for i in range(2000))
write("hrules", page("hrules", rules, used))

# 7. 100,000 inline spans: a hundred thousand inline boxes in one flow.
write("hspans", page("hspans", "", "<span>s</span>" * 100000 + "\n"))

# 8. 5,000 pictures by address: each stands an address the page server answers.
write("hpics", page("hpics", "", "".join('<img src="/pic/%d.png" alt="p%d"> ' % (i, i) for i in range(5000)) + "\n"))

print("wrote the TASK28 hostile set to", DIR)