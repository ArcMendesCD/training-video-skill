"""Written step-by-step guide in Markdown with annotated screenshots, built from the script and its captures."""
import os
import shutil

from .renderer import Renderer, annotated_still


def build_guide(project, script, height):
    """Write out/guide/<title>.md and its images; returns the Markdown path."""
    out_dir = project.path("out", "guide")
    img_dir = os.path.join(out_dir, "images")
    if os.path.isdir(img_dir):
        shutil.rmtree(img_dir)
    os.makedirs(img_dir)
    R = Renderer(project, height, subtitles=False)
    md = [f"# {script.get('title') or project.out_name()}", ""]
    if script.get("subtitle"):
        md += [f"_{script['subtitle']}_", ""]
    number = 0
    for scene in script["scenes"]:
        kind = scene.get("type")
        if kind == "intro" and scene.get("narration"):
            md += [scene["narration"], ""]
        elif kind == "slide":
            md += [f"## {scene.get('title', '')}", ""] + [f"- {b}" for b in scene.get("bullets") or []] + [""]
        elif kind == "image" and scene.get("file"):
            src = project.rel(scene["file"])
            if os.path.exists(src):
                name = os.path.basename(src)
                shutil.copyfile(src, os.path.join(img_dir, name))
                md += [f"## {scene.get('title', '')}", "", scene.get("narration", ""), "",
                       f"![{scene.get('title', '')}](images/{name})", ""]
        elif kind == "screen":
            md += [f"## {scene.get('section') or 'Steps'}", ""]
            for step in scene.get("steps") or []:
                if not step.get("_cap") or not step.get("narration"):
                    continue
                number += 1
                md += [f"{number}. {step['narration']}", ""]
                path = annotated_still(R, step, os.path.join(img_dir, f"{step['_id']}.jpg"))
                if path:
                    md += [f"   ![Step {number}](images/{os.path.basename(path)})", ""]
        elif kind == "outro" and scene.get("narration"):
            md += ["---", "", scene["narration"], ""]
    path = os.path.join(out_dir, project.out_name() + ".md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    return path
