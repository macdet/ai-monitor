from setuptools import setup, find_packages

setup(
    name="ai-observatory",
    version="0.1.0",
    packages=find_packages(),
    install_requires=[
        # sqlite3 ist Python-stdlib und muss nicht (kann nicht) per pip installiert werden.
        "requests",
        "click",
    ],
    entry_points={
        'console_scripts': [
            'aiobs=src.cli.main:main',
        ],
    },
)