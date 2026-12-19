# Dynamic registration helper for the application Quadlet suite; loaded after
# tests/helpers-register.bash and tests/helpers.bash.
# shellcheck disable=SC2154,SC2034

# `register` is a @test bats only understands as a loop: its description is the
# text the shell suite printed after `ok `, which the conversion compared by name. bats
# also refuses two tests with the same description and the same body, and this
# suite registers one check over one item more than once -- one image in two
# stages of a unit, one readiness instance for three volumes of a facade -- so
# `registered` appends a counter to the body. Every checker ignores an argument
# past the ones it reads.
registered_count=0
registered() { # description command...
	registered_count=$((registered_count + 1))
	register "$1" "${@:2}" "#$registered_count"
}
