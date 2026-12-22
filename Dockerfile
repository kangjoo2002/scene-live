FROM eclipse-temurin:21-jre-jammy@sha256:c49679030e6d840bd2ec87f6f0fe4bef44f788db4b80128c2b09f71563aa1a7f
WORKDIR /app
COPY build/libs/scene-live.jar app.jar
USER 10001
ENTRYPOINT ["java","-jar","app.jar"]
