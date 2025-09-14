# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Development Guide

## Commands
- **Build/Run**: `pipenv run python main.py` or `./run.sh`
- **Lint**: `pipenv run ruff check`
- **Lint with fixes**: `pipenv run ruff check --fix`
- **Install**: `pipenv install`
- **Dev Install**: `pipenv install --dev`

## Code Style
- **Imports**: Group standard library, third-party, and local imports
- **Typing**: Use type hints for function parameters and return values
- **Naming**: Use snake_case for variables/functions, PascalCase for classes
- **Error Handling**: Use try/except with specific exceptions, avoid broad exceptions
- **Async**: Use asyncio for I/O operations, prefer `await` over callbacks
- **Formatting**: Follow PEP 8, max line length 100 characters
- **Documentation**: Add docstrings for classes and non-trivial functions
- **Security**: Never expose API keys, use pyrage for encryption/decryption
- **Logging**: Use the logging module with appropriate levels
- **Media Handling**: Use descriptive labels for media types (photos, videos, files)
- **Encryption**: Always encrypt data before writing to disk; download to memory first

## Project Structure
- **main.py**: Entry point with Telegram client setup, message processing, and OpenAI summarization
- **data.py**: Storage class handling encrypted data persistence with pyrage encryption
- **data/messages/**: Encrypted message files organized by chat/channel ID
- **data/sessions/**: Encrypted Telegram session data
- **run.sh**: Convenience script to run the application
- **Pipfile**: Python dependencies including telethon, pyrage, openai

## Architecture
- **Async I/O**: All operations use asyncio for concurrent processing
- **Encryption-first**: All data (messages, media, sessions) encrypted before disk storage
- **OpenAI Integration**: GPT-4 model used for intelligent message summarization
- **Media Handling**: Downloads media to memory, encrypts, then saves to avoid disk exposure
- **Environment Variables**: Secure credential management via environment variables