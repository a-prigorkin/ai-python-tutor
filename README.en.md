# AI Python Tutor

[Русский](README.md) · **[English](README.en.md)** · [Қазақша](README.kz.md)

AI Python Tutor runs on your own computer and helps teenagers learn to write Python. In one window, you can ask a question, move code from the answer into the editor, run it, change it, and work through any errors. The tutor offers exercises and keeps a history of your lessons. The interface is available in Russian, Kazakh, and English.

For lessons, you need a Mac with an Apple M-series chip and a browser. You need an internet connection to download the software, Docker image, and large language model (LLM) the first time. Once those downloads are complete, the tutor works offline.

## How does AI Tutor work?
Student asks the tutor a question, receives a sample program, runs the code, and experiments with the results on their own:

https://github.com/user-attachments/assets/3da617ac-6eff-4613-8467-a4c2d322f1e4

## Why Python?

**Python has dozens of uses, from automating everyday tasks to developing new technologies.**

- **Business automation** — build bots, connect business systems, automate routine work, and reduce operating costs.
- **Accounting automation** — process invoices, reconcile bank transactions, generate reports automatically, and work with Excel.
- **Data analytics** — analyze large datasets, identify patterns, and build interactive dashboards and reports.
- **Finance and investment (FinTech)** — build financial models, analyze stock markets, assess risk, and develop trading algorithms.
- **Web development** — build websites, online stores, and customer portals by connecting a FastAPI backend to a web frontend.
- **Internet of Things (IoT)** — build smart home systems, automate manufacturing processes, and control equipment remotely.
- **Artificial intelligence and machine learning (AI & ML)** — train neural networks and build AI agents, intelligent assistants, and predictive models.

## Which Macs can run the tutor?

The tutor is designed for **Macs with an Apple M-series chip, starting with the M1**. These include MacBook Air, MacBook Pro, iMac, Mac mini, Mac Studio, and Mac Pro models with these chips. To check the chip and memory, open the Apple menu  and choose **About This Mac**. On M-series chips, Ollama uses the GPU cores. The model and the conversation context share the Mac’s unified memory. [Ollama system requirements](https://docs.ollama.com/macos)

| Use | Suggested unified memory (RAM) | Free SSD space | Model and download size |
| --- | ---: | ---: | --- |
| Getting started | 16 GB or more | About 20 GB | `qwen2.5-coder:7b`, about 4.7 GB |
| Running the default model | 32 GB or more | About 40 GB | `qwen3-coder:30b`, about 19 GB |

Leave memory for macOS, your browser, and Docker as well. Longer conversations use more memory. [7B model](https://ollama.com/library/qwen2.5-coder:7b) · [30B model](https://ollama.com/library/qwen3-coder:30b)

If you’re buying a Mac, 32 GB of RAM or more leaves room for future needs. You can’t upgrade the memory later.

### Buying a used Mac

A used Mac with an M-series chip (M1 or later) and enough memory for your chosen model can run the tutor. Before you pay, check the following.

- [ ] **Activation Lock (iCloud Lock).** Ask the seller to turn off Find My and erase the Mac using **Erase All Content and Settings**. Connect the Mac to the internet. If activation asks for the previous owner’s Apple Account, wait to pay until the owner removes the Mac from their account and you can activate it. [Activation Lock on Mac](https://support.apple.com/en-us/102541)
- [ ] **Device management by an organization (MDM).** If the **Remote Management** screen appears during initial setup, hold off on paying. For a former work or school Mac, ask for confirmation that the organization has released the device with that exact serial number from Apple Business or Apple School Manager. After release, ask the seller to erase and restore the Mac. Connect it to the internet and go through setup as far as creating a local account. Check that setup no longer requires you to enroll this Mac in the organization’s device management system. [Releasing a device from an organization](https://support.apple.com/guide/business/release-devices-axmec4d28461/1/web/1)
- [ ] **External monitor.** A Mac mini, Mac Studio, or MacBook with a damaged built-in display can use an external monitor via HDMI or a USB-C/Thunderbolt port that supports video. Before paying, connect the monitor, power, an external keyboard, and a mouse. Start the Mac from a full shutdown and check that you can see both the activation and login screens on the monitor. [Connecting a display](https://support.apple.com/en-us/102555) · [Using a MacBook with the lid closed](https://support.apple.com/en-us/102501)

## Install and run AI Python Tutor for the first time

Install **Python 3.13.x** for macOS, **Ollama** to download and run the model, and **Docker Desktop for Apple silicon** to run the code you write during lessons. Open Ollama and Docker Desktop. The project includes the compiled styles, so you can use the tutor without installing Node.js. [Python for macOS](https://www.python.org/downloads/macos/) · [Ollama](https://ollama.com/download/mac) · [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/)

**1. Open the project folder.** On the repository page, choose **Code → Download ZIP** and unzip the archive. In Terminal, type `cd` followed by a space. Drag the folder containing `requirements.txt` from Finder into the Terminal window and press Return. The `cd` command switches to that folder so the next commands can find the project files.

**2. Check the installed software.** Run one command at a time and wait for the result.

| Command | What it does and why |
| --- | --- |
| `python3.13 --version` | Shows your Python version. The following steps expect `Python 3.13.x`. |
| `docker info` | Checks Docker’s status. The `Server` section confirms that the engine is ready to build images and run containers. |
| `ollama list` | Asks Ollama to list the models already downloaded. The list can be empty on a fresh installation. |

**3. Set up Python and the local configuration.**

| Command | What it does and why |
| --- | --- |
| `python3.13 -m venv .venv` | Creates an isolated Python environment in the project folder for the tutor’s libraries. |
| `source .venv/bin/activate` | Activates that environment in this Terminal window. The next command will install libraries into it. |
| `python -m pip install -r requirements.txt` | Downloads the libraries listed for the app and installs them in the active environment. |
| `cp -n .env.example .env` | Creates your local settings file from the template. The `-n` flag protects existing settings from being overwritten. |

**4. Choose a model before the first launch.**

**If your Mac has 16 GB of memory**

Use the smaller model and limit how much memory the conversation can use. Run `open -e .env` to open the settings in TextEdit. Replace the two corresponding lines in the file with the following values and save it.

```dotenv
OLLAMA_MODEL=qwen2.5-coder:7b
OLLAMA_NUM_CTX=4096
```

Run `ollama pull qwen2.5-coder:7b` to download the selected model to your Mac.

**If your Mac has 32 GB of memory or more**

The settings template already selects `qwen3-coder:30b` with a context length of 8192 tokens. Run `ollama pull qwen3-coder:30b` to download it. For either option, you can skip the download if `ollama list` already shows your chosen model.

**5. Set up code execution and start the tutor.**

| Command | What it does and why |
| --- | --- |
| `docker build -t python-teacher-runner:1 runner` | Reads the build instructions from the `runner` folder, downloads the base Python image if needed, and builds a local image with the name the editor expects. Docker creates containers from this image to run your examples. |
| `bash run_local.sh` | Reads `.env`, checks that the libraries and styles are present, and starts the app’s web server. Keep this Terminal window open during the lesson. |

Open the [chat on this Mac](http://127.0.0.1:8000/chat). Ask “What does the print function do?” and wait for the model’s reply. In the editor, enter `print(2 + 2)` and click **Run**. An output of `4` confirms that Docker ran your code.

## Your next lesson

Open Ollama and Docker Desktop. In a new Terminal window, go to the project folder as in step 1. Run `source .venv/bin/activate` to select the project environment, then `bash run_local.sh` to start the server. To stop the server, press **Ctrl+C** in that window.

On the first launch, the app creates `python_teacher.db` with an empty lesson history. After that, it stores your choice of model in the database. You can change models in the chat or in the app settings. To use a different model, download it in Ollama first. Use the editor to run short programs and try an example of your own to check the model’s answer.
