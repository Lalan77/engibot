
from setuptools import find_packages, setup

package_name = 'engibot'

setup(
    name=package_name,
    version='0.1.0',

    packages=find_packages(
        include=['engibot', 'engibot.*']
    ),

    python_requires='>=3.12',

    install_requires=[
        'python-telegram-bot[job-queue]==22.8',
        'httpx>=0.27,<0.29',
        'python-dotenv>=1.0,<2.0',
        'pypdf>=5,<7',
    ],

    extras_require={
        'test': [
            'pytest>=8.4,<10.0',
        ],
    },

    author='Alejandro Lalana Sáez',

    description=(
        'Robot software autónomo para la búsqueda, '
        'clasificación y seguimiento de ofertas '
        'de empleo y prácticas en ingeniería.'
    ),

    entry_points={
        'console_scripts': [
            'engibot = engibot.main:main',
        ],
    },
)
