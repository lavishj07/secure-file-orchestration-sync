#!/bin/bash
set -e

# Ensure directories exist
mkdir -p certs data logs

# Generate certificates if they don't exist
if [ ! -f certs/dev-cert.pem ] || [ ! -f certs/dev-key.pem ]; then
    echo "SSL Certificate or key not found. Generating self-signed development certificates..."
    python scripts/generate_certificate.py --out-dir certs
fi

# Run the bootstrapper/setup script if .env doesn't exist
if [ ! -f .env ]; then
    echo "No .env file found. Creating default configuration..."
    python scripts/development_setup.py
fi

# Start the server
echo "Starting SFOS Server..."
exec python -m server
