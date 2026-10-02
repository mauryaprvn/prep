FROM golang:1.26 AS build
WORKDIR /src
COPY . .
RUN CGO_ENABLED=0 go build -o /orders ./cmd/orders

FROM gcr.io/distroless/static-debian12
COPY --from=build /orders /orders
USER nonroot
ENTRYPOINT ["/orders"]
