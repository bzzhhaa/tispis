from flask import Flask, redirect, render_template, request, url_for

from inference import InferenceEngine, InputError

app = Flask(__name__)
engine = InferenceEngine()

FORM_FIELDS = (
    "kurs",
    "izmenenie",
    "trend",
    "rsi",
    "volatilnost",
    "obyom",
    "stavka",
    "novosti",
)


def _empty_form():
    return {name: "" for name in FORM_FIELDS}


def _read_form():
    return {name: (request.form.get(name) or "").strip() for name in FORM_FIELDS}


def _page(form, error=False, result=None):
    return render_template(
        "index.html",
        form=form,
        error=error,
        result=result,
        schema=engine.input_schema(),
        limits=engine.input_limits(),
        rule_count=engine.rule_count(),
    )


@app.route("/")
def index():
    return _page(_empty_form())


@app.route("/evaluate", methods=["POST"])
def evaluate():
    form = _read_form()
    try:
        result = engine.run_diagnosis(form)
    except InputError:
        return _page(form, error=True)
    return _page(form, result=result)


@app.route("/clear", methods=["GET", "POST"])
def clear():
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
