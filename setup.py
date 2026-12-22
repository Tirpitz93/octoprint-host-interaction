from setuptools import find_packages, setup


setup(
    name="OctoPrint-PrusaLCD",
    version="0.1.0",
    description="Mirror and control a Prusa firmware LCD from OctoPrint",
    author="Prusa Firmware contributors",
    packages=find_packages(),
    include_package_data=True,
    package_data={
        "octoprint_prusalcd": [
            "static/css/*.css",
            "static/js/*.js",
            "templates/*.jinja2",
        ]
    },
    python_requires=">=3.9",
    entry_points={
        "octoprint.plugin": ["prusalcd = octoprint_prusalcd"],
    },
    classifiers=[
        "Environment :: Plugins",
        "Framework :: OctoPrint",
        "Programming Language :: Python :: 3",
    ],
)
