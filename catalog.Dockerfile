FROM registry.redhat.io/openshift4/ose-operator-registry-rhel9:v4.23.0

LABEL operators.operatorframework.io.index.configs.v1=/configs
COPY catalog /configs
RUN ["/bin/opm", "validate", "/configs"]
ENTRYPOINT ["/bin/opm"]
CMD ["serve", "/configs"]
