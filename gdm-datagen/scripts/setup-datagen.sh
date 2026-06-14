#!/bin/bash
set -e

# setup-datagen.sh — Install JDK8, Maven, and GNU coreutils for LDBC datagen

echo "Checking prerequisites..."

if [[ `uname` == 'Darwin' ]]; then
    echo "macOS detected. Checking GNU coreutils..."
    if ! which greadlink gsed gzcat > /dev/null 2>&1; then
        echo "Installing GNU coreutils and gnu-sed via Homebrew..."
        brew install coreutils gnu-sed
    else
        echo "GNU coreutils already installed."
    fi
    
    if ! which java > /dev/null 2>&1; then
        echo "Installing OpenJDK 8 via Homebrew..."
        brew install openjdk@8
    else
        echo "Java already installed."
    fi
    
    if ! which mvn > /dev/null 2>&1; then
        echo "Installing Maven via Homebrew..."
        brew install maven
    else
        echo "Maven already installed."
    fi
else
    echo "Linux detected."
    if ! dpkg -l | grep -q openjdk-8-jdk; then
        echo "Installing OpenJDK 8..."
        sudo apt-get update && sudo apt-get install -y openjdk-8-jdk
    fi
    if ! dpkg -l | grep -q maven; then
        echo "Installing Maven..."
        sudo apt-get install -y maven
    fi
fi

echo "Prerequisites check complete."
