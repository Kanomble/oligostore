"""Include the original *_tests modules in default Django discovery."""


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromNames([
        "core.tests.models_tests",
        "core.tests.services_tests",
        "core.tests.views_tests",
    ])
