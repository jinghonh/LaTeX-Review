"""CAS content should survive without executing the template or requiring a PDF."""
import re

from latex_review import compare_projects, parse_project, render_preview, resolve_sources


def preview(tmp_path, body):
    source = (r"""\documentclass[a4paper,fleqn]{cas-sc}
\usepackage{algorithm,algpseudocode}
\newtheorem{proposition}{Proposition}
\begin{document}
""" + body + r"\end{document}")
    (tmp_path / "main.tex").write_text(source)
    with resolve_sources(entry="main.tex", old_dir=tmp_path, new_dir=tmp_path) as pair:
        project = parse_project(pair.new.expand(), include_title=True)
        result = render_preview(None, project)
    assert (tmp_path / "main.tex").read_text() == source
    return project, result


def test_cas_front_matter_and_credits(tmp_path):
    project, result = preview(tmp_path, r"""
\clubpenalty=5000
\widowpenalty=5000
\displaywidowpenalty=5000
\shorttitle{Running head}
\shortauthors{Doe et al.}
\let\printorcid\relax
\title[mode=title]{Long title}\tnotemark[1]
\tnotetext[1]{Funded by R\&D}
\author[1]{Jane Doe}[orcid=0000-0000-0000-0001]
\ead{jane@example.org}
\credit{Writing \& editing}
\author[1]{John Roe}
\cormark[1]\credit{Validation}
\affiliation[1]{organization={Lab, Institute},city={Beijing},country={China}}
\cortext[1]{Corresponding author.}
\begin{abstract}Abstract text.\end{abstract}
\begin{keywords}\raggedright Test \sep Example\end{keywords}
\ExplSyntaxOn
\keys_set:nn { stm / mktitle } { nologo }
% keyword overlay
\box_gset_wd:Nn \g_stm_key_box { 0pt }
\ExplSyntaxOff
\maketitle
\hypersetup{pdfauthor={Jane Doe, John Roe}}
\section{Intro}\label{sec:a}
\Needspace{5\baselineskip}
Body text.
\FloatBarrier
\printcredits
""")
    html = result._content
    assert "此处暂无法预览" not in html and not result.diagnostics
    assert '<sup>*</sup>' in html
    assert not any(s in html for s in ("=5000", "Running head", "_set:nn", "_stm_key_box", "organization=", "pdfauthor="))
    for s in ("Long title", "Funded by R&amp;D", "Jane Doe", "John Roe", "jane@example.org",
              "Lab, Institute", "Beijing", "China", "Corresponding author.", "Abstract text.", "Body text."):
        assert s in html
    after = html.split("Body text.")[-1]
    assert after.index("Jane Doe") < after.index("Writing &amp; editing") < after.index("John Roe") < after.index("Validation")
    assert [n.review.raw_latex for n in project.nodes if n.review.type == "paragraph"][-1] == "Body text."


def test_cas_floats_and_math(tmp_path):
    (tmp_path / "plot.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    project, result = preview(tmp_path, r"""
\begin{figure}\includegraphics[height=.25\textheight]{plot.pdf}
\caption{A figure}\label{fig:plot}\end{figure}
\begin{table}\caption{A table}\label{tab:stats}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lc@{}}
\makebox[55pt][l]{\textbf{Task}} & Score\\
A & 7\\
\end{tabular*}\end{table}
\(A\subsetneq B\) and \(x\gets y\).
\begin{equation}\label{eq:a}x\vphantom{X}=1\end{equation}
""")
    assert not [n for n in project.nodes if n.review.type == "fallback"]
    assert project.numbering.labels == {"fig:plot": "1", "tab:stats": "1", "eq:a": "1"}
    assert "<strong>Task</strong>" in result._content and "Score" in result._content
    assert "此处暂无法预览" not in result._content and not result.diagnostics


def test_algorithm_steps_preserve_math_references_and_separate_counters(tmp_path):
    project, result = preview(tmp_path, r"""
\section{Intro}
\section{Method}
\begin{equation}\label{eq:test}a=b\end{equation}
\begin{algorithm}[!htbp]
\caption{Train}\label{alg:one}
\small
\begin{algorithmic}[1]
\Require Input $x$
\Ensure Output $y$
\Statex \textbf{First stage}
\While{$x<1$}
  \For{each $i$}
    \State Update $x$ via \eqref{eq:test}
  \EndFor
\EndWhile
\State \Return $y$
\end{algorithmic}
\end{algorithm}
\begin{proposition}\label{prop:a}Statement.\end{proposition}
\begin{proposition}\label{prop:b}Next.\end{proposition}
See \ref{alg:one}, \ref{prop:a}, \ref{prop:b}.
""")
    assert not result.diagnostics
    html = result._content
    assert "此处暂无法预览" not in html
    assert all(word in html for word in ("Algorithm 1", "Train", "Input", "Output", "First stage", "Update", "Return"))
    assert html.count('class="cross-ref"') == 4 and ">(1)</a>" in html
    assert html.count('class="math-tex"') == 7
    assert re.findall(r'<li value="(\d+)"', html) == ["1", "2", "3", "4", "5", "6"]
    assert project.numbering.labels == {"eq:test": "1", "alg:one": "1", "prop:a": "1", "prop:b": "2"}
    assert re.search(r"while.*?for.*?Update.*?end for.*?end while", html, re.I | re.S)


def test_algorithm_edits_still_appear_in_comparisons(tmp_path):
    body = r"""\section{Method}
\begin{algorithm}\caption{Train}\label{alg:train}
\begin{algorithmic}\State Initialize weights\end{algorithmic}
\end{algorithm}"""
    old, _ = preview(tmp_path, body)
    new, _ = preview(tmp_path, body.replace("Initialize", "Update"))
    changes = compare_projects(old, new).document.changes
    assert [(c.kind, c.node_type) for c in changes] == [("modified", "algorithm")]


def test_equation_inside_proposition_has_its_own_link_target(tmp_path):
    project, result = preview(tmp_path, r"""
\begin{proposition}\label{prop:a}
\begin{equation}\label{eq:a}x=1\end{equation}
\end{proposition}
See \ref{prop:a} and \eqref{eq:a}.
""")
    for key, kind in (("prop:a", "theorem"), ("eq:a", "equation")):
        target = project.labels[key]
        assert project.by_id()[target].review.type == kind
        assert f'href="#new-{target}"' in result._content


def test_unrecognized_content_is_not_silently_discarded(tmp_path):
    _, result = preview(tmp_path, r"""
\ExplSyntaxOn
\Unrecognized{Keep this}
\ExplSyntaxOff
\begin{table}\caption{Words}\begin{tabular}{c}\UnknownCell{Q}\\\end{tabular}\end{table}
""")
    assert "此处暂无法预览" in result._content
    assert len([d for d in result.diagnostics if d.code == "unknown_latex"]) >= 2
