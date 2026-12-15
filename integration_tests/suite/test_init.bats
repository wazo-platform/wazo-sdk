#!/usr/bin/env bats

load helpers.bash

setup_file() {
    build_image
}

setup() {
    common_setup
    export WDK_EXTRA_CONFIG='init: {packages: []}'
    docker_exec rm -rf /usr/src/wazo
}

teardown() {
    common_teardown
}

@test "init creates the remote source directory" {
    run run_wdk init
    [ "$status" -eq 0 ]

    docker_exec test -d /usr/src/wazo
}

@test "mount works on a fresh target after init" {
    run_wdk init
    run_wdk mount wazo-test-service

    docker_exec test -f /usr/src/wazo/wazo-test-service/setup.py
}
