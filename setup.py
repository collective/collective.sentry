"""
collective.sentry
"""

from setuptools import setup

import os


def read(*rnames):
    return open(os.path.join(os.path.dirname(__file__), *rnames)).read()


version = "3.0.2.dev0"

long_description = (
    read("README.rst") + "\n" + read("CHANGES.rst") + "\n" + read("CONTRIBUTORS.rst")
)

setup(
    name="collective.sentry",
    version=version,
    description="Sentry integration for Zope 5 and 6 and Plone 6",
    long_description=long_description,
    long_description_content_type="text/x-rst",
    python_requires=">=3.11",
    # Get more strings from
    # http://www.python.org/pypi?%3Aaction=list_classifiers
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Programming Language :: Python",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Programming Language :: Python :: 3.14",
        "Programming Language :: Python :: 3.15",
        "Framework :: Plone",
        "Framework :: Plone :: 6.2",
        "Framework :: Plone :: 6.3",
        "Framework :: Zope",
        "Framework :: Zope :: 5",
        "Framework :: Zope :: 6",
        "Topic :: Software Development :: Libraries :: Python Modules",
    ],
    keywords="policy",
    author="Andreas Jung",
    author_email="info@zopyx.com",
    license_expression="GPL-2.0-only",
    include_package_data=True,
    project_urls={
        "Code": "https://github.com/collective/collective.sentry",
        "Tracker": "https://github.com/collective/collective.sentry/issues",
    },
    zip_safe=False,
    install_requires=["sentry-sdk>2.27.0", "Zope"],
    extras_require={"test": ["plone.app.testing", "plone.testing"]},
    entry_points="""
      # -*- Entry points -*-
      [z3c.autoinclude.plugin]
      target = plone
      """,
)
